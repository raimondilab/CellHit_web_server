import json
import os
import sqlite3
from fastapi import HTTPException
from io import StringIO

from . import schemas
from typing import List, Optional

# other imports
from model import models
from model.database import DBSession
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from tasks import worker
from strawberry.file_uploads import Upload
import pandas as pd
import mimetypes


# Neighbor filter fields mapped to the columns of each neighbor type
NEIGHBOR_COLUMNS = {
    "transcriptomic": {
        "neigh_cell_line": "transcr_ccle_neigh",
        "neigh_ccle_oncotree": "transcr_ccle_neigh_oncotree",
        "neigh_tcga_site": "transcr_tcga_neigh_site",
        "neigh_tcga_diagnosis": "transcr_tcga_neigh_diagnosis",
    },
    "response": {
        "neigh_cell_line": "response_ccle_neigh",
        "neigh_ccle_oncotree": "response_ccle_neigh_oncotree",
        "neigh_tcga_site": "response_tcga_neigh_site",
        "neigh_tcga_diagnosis": "response_tcga_neigh_diagnosis",
    },
}

# Neighbor fields matched exactly (IDs); the others use a case-insensitive partial match
EXACT_NEIGHBOR_FIELDS = {"neigh_cell_line"}

# A page of the result table is normally a handful of rows; this only stops a single
# call from asking for the whole table, which is what reading it by page avoids
TABLE_PAGE_MAX = 50000

# Most values a single filter may list, so that one call cannot build an endless query
TABLE_FILTER_MAX = 5000


def _table_columns(conn):
    return [row[1] for row in conn.execute('PRAGMA table_info(predictions)')]


def _table_json_columns(conn):
    """Names of the columns stored as JSON text, as recorded when the table was written."""
    try:
        row = conn.execute("SELECT value FROM predictions_meta WHERE key = 'json_columns'").fetchone()
    except sqlite3.Error:
        return []
    return json.loads(row[0]) if row else []


def _table_connect(task_id):
    """Open the task's table read-only, or None when the task has no table file."""
    path = worker.table_sqlite_path(task_id)
    if not os.path.exists(path):
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _in_clause(column, values):
    """A quoted IN clause and its parameters, for a filter that lists several values."""
    values = list(values)[:TABLE_FILTER_MAX]
    placeholders = ", ".join("?" * len(values))
    return f'"{column}" IN ({placeholders})', values


def _table_where(datasets, drugs):
    """The WHERE of the current filter; an empty list means the filter is not applied."""
    clauses, params = [], []
    for column, values in (("dataset", datasets), ("DrugName", drugs)):
        if values:
            clause, used = _in_clause(column, values)
            clauses.append(clause)
            params.extend(used)
    return (f" WHERE {' AND '.join(clauses)}" if clauses else ""), params


def read_table_page(task_id, datasets=None, drugs=None, offset=0, limit=5,
                    sort_field=None, sort_order=0):
    """Read one page of a task's predictions table.

    `sort_field` is used only when it is the name of a real column, which is what
    keeps it out of the SQL. `sort_order` follows the table component: -1 descending.
    """
    conn = _table_connect(task_id)
    if conn is None:
        return None

    offset = max(0, int(offset))
    limit = max(1, min(int(limit), TABLE_PAGE_MAX))

    try:
        columns = _table_columns(conn)
        json_columns = [column for column in _table_json_columns(conn) if column in columns]
        where, params = _table_where(datasets, drugs)

        total = conn.execute(f"SELECT COUNT(*) FROM predictions{where}", params).fetchone()[0]

        order = ""
        if sort_field in columns:
            order = f' ORDER BY "{sort_field}" ' + ("DESC" if int(sort_order) < 0 else "ASC")

        selected = ", ".join(f'"{column}"' for column in columns)
        rows = conn.execute(
            f"SELECT {selected} FROM predictions{where}{order} LIMIT ? OFFSET ?",
            params + [limit, offset]).fetchall()
    finally:
        conn.close()

    records = []
    for row in rows:
        record = dict(zip(columns, row))
        for column in json_columns:
            value = record.get(column)
            if isinstance(value, str):
                try:
                    record[column] = json.loads(value)
                except ValueError:
                    pass
        records.append(record)

    return {"rows": records, "total": total, "offset": offset, "limit": limit}


def read_table_filters(task_id, datasets=None):
    """What the filters of a task offer: every dataset, the drugs of the chosen ones, the count.

    `datasets` empty means no dataset is chosen, so the drugs and the count cover the
    whole table, which is what the filters show before anything is picked.
    """
    conn = _table_connect(task_id)
    if conn is None:
        return None

    try:
        all_datasets = [row[0] for row in conn.execute(
            'SELECT DISTINCT "dataset" FROM predictions ORDER BY "dataset"')]

        where, params = _table_where(datasets, None)

        drugs = [row[0] for row in conn.execute(
            f'SELECT DISTINCT "DrugName" FROM predictions{where} ORDER BY "DrugName"', params)]
        total = conn.execute(f"SELECT COUNT(*) FROM predictions{where}", params).fetchone()[0]
    finally:
        conn.close()

    return {"datasets": all_datasets, "drugs": drugs, "total": total}


def read_heatmap_frame(task_id, dataset):
    """The three columns the heatmap is built from, for one dataset of a task.

    The heatmap only pivots index, prediction and DrugName, so the other columns of
    the table are never read.
    """
    conn = _table_connect(task_id)
    if conn is None:
        return None

    try:
        rows = conn.execute(
            'SELECT "index", "prediction", "DrugName" FROM predictions WHERE "dataset" = ?',
            [dataset]).fetchall()
    finally:
        conn.close()

    return pd.DataFrame(rows, columns=["index", "prediction", "DrugName"])


def apply_pagination(query, model, pagination: (schemas.PaginationInput | None)):
    """Apply the optional drug, sample, neighbor and sample annotation filters, then offset and limit."""
    if pagination is None:
        return query

    if pagination.drug is not None:
        query = query.filter(model.drug_name == pagination.drug)

    if pagination.sample is not None:
        query = query.filter(model.sample_index == pagination.sample)

    neighbor_filters = {
        field: getattr(pagination, field)
        for field in NEIGHBOR_COLUMNS["transcriptomic"]
        if getattr(pagination, field) is not None
    }
    if neighbor_filters:
        if pagination.neighbor not in NEIGHBOR_COLUMNS:
            raise ValueError('Neighbor filters require neighbor: "transcriptomic" or "response".')
        # Neighbor columns are not indexed: the drug index keeps the scan small
        if pagination.drug is None:
            raise ValueError("Neighbor filters require a drug.")
        columns = NEIGHBOR_COLUMNS[pagination.neighbor]
        for field, value in neighbor_filters.items():
            column = getattr(model, columns[field])
            if field in EXACT_NEIGHBOR_FIELDS:
                query = query.filter(column == value)
            else:
                query = query.filter(func.lower(column).contains(value.lower(), autoescape=True))

    annotation = models.SampleAnnotation
    annotation_filters = []
    if pagination.tissue is not None:
        annotation_filters.append(func.lower(annotation.tissue).contains(pagination.tissue.lower(), autoescape=True))
    if pagination.disease is not None:
        annotation_filters.append(func.lower(annotation.disease).contains(pagination.disease.lower(), autoescape=True))
    if pagination.tcga_code is not None:
        annotation_filters.append(func.upper(annotation.tcga_code) == pagination.tcga_code.upper())
    if pagination.oncotree_code is not None:
        annotation_filters.append(func.upper(annotation.oncotree_code) == pagination.oncotree_code.upper())
    if annotation_filters:
        samples = select(annotation.sample_index).where(*annotation_filters)
        query = query.filter(model.sample_index.in_(samples))

    return query.offset(pagination.offset).limit(pagination.limit)


class QueryResolver:

    @staticmethod
    def get_gdsc(pagination: (schemas.PaginationInput | None) = None) -> List[schemas.Gdsc]:

        db = DBSession()
        try:

            query = db.query(models.Gdsc)

            query = apply_pagination(query, models.Gdsc, pagination)

            data = query.all()

        except OperationalError:
            db.rollback()
            db.close()

            # Attempt reconnection and retry the operation
            db = DBSession()
            query = db.query(models.Gdsc)

            query = apply_pagination(query, models.Gdsc, pagination)

            data = query.all()

        finally:
            db.close()
        return data

    @staticmethod
    def get_gdsc_drug(drug: str) -> List[schemas.Gdsc]:

        db = DBSession()
        try:
            drug_data = db.query(models.Gdsc).filter(models.Gdsc.drug_name.like(f"%{drug}%")).all()

        except OperationalError:
            db.rollback()
            db.close()

            # Attempt reconnection and retry the operation
            db = DBSession()
            drug_data = db.query(models.Gdsc).filter(models.Gdsc.drug_name.like(f"%{drug}%")).all()

        finally:
            db.close()
        return drug_data

    @staticmethod
    def get_prism(pagination: (schemas.PaginationInput | None) = None) -> List[schemas.Prism]:

        db = DBSession()
        try:
            query = db.query(models.Prism)

            query = apply_pagination(query, models.Prism, pagination)

            data = query.all()

        except OperationalError:
            db.rollback()
            db.close()

            # Attempt reconnection and retry the operation
            db = DBSession()
            query = db.query(models.Prism)

            query = apply_pagination(query, models.Prism, pagination)

            data = query.all()

        finally:
            db.close()
        return data

    @staticmethod
    def get_prism_drug(drug: str) -> List[schemas.Prism]:

        db = DBSession()
        try:
            drug_data = db.query(models.Prism).filter(models.Prism.drug_name.like(f"%{drug}%")).all()

        except OperationalError:
            db.rollback()
            db.close()

            # Attempt reconnection and retry the operation
            db = DBSession()
            drug_data = db.query(models.Prism).filter(models.Prism.drug_name.like(f"%{drug}%")).all()

        finally:
            db.close()
        return drug_data

    @staticmethod
    def get_databases() -> List[schemas.DatabaseUnion]:
        db = DBSession()
        final_data = []
        try:
            query_gdsc = db.query(models.Gdsc).limit(10)
            query_prism = db.query(models.Prism).limit(10)

            data_gdsc = query_gdsc.all()
            data_prism = query_prism.all()

            for item in data_gdsc:
                gdsc_item = schemas.Gdsc(
                    gdsc_id=item.gdsc_id,
                    drug_name=item.drug_name,
                    drug_id=item.drug_id,
                    source=item.source,
                    sample_index=item.sample_index,
                    predictions=item.predictions,
                    predictions_std=item.predictions_std,
                    quantile_score=item.quantile_score,
                    experimental_min=item.experimental_min,
                    experimental_median=item.experimental_median,
                    experimental_max=item.experimental_max,
                    model_mse=item.model_mse,
                    model_corr=item.model_corr,
                    transcr_ccle_neigh=item.transcr_ccle_neigh,
                    transcr_ccle_neigh_celllinename=item.transcr_ccle_neigh_celllinename,
                    transcr_ccle_neigh_oncotree=item.transcr_ccle_neigh_oncotree,
                    response_ccle_neigh=item.response_ccle_neigh,
                    response_ccle_neigh_celllinename=item.response_ccle_neigh_celllinename,
                    response_ccle_neigh_oncotree=item.response_ccle_neigh_oncotree,
                    transcr_tcga_neigh=item.transcr_tcga_neigh,
                    transcr_tcga_neigh_diagnosis=item.transcr_tcga_neigh_diagnosis,
                    transcr_tcga_neigh_site=item.transcr_tcga_neigh_site,
                    response_tcga_neigh=item.response_tcga_neigh,
                    response_tcga_neigh_diagnosis=item.response_tcga_neigh_diagnosis,
                    response_tcga_neigh_site=item.response_tcga_neigh_site,
                    putative_target=item.putative_target,
                    top_local_shap_genes=item.top_local_shap_genes,
                    recovered_target=item.recovered_target
                )
                final_data.append(gdsc_item)

            for item in data_prism:
                prism_item = schemas.Prism(
                    prism_id=item.prism_id,
                    drug_name=item.drug_name,
                    drug_id=item.drug_id,
                    source=item.source,
                    sample_index=item.sample_index,
                    predictions=item.predictions,
                    predictions_std=item.predictions_std,
                    quantile_score=item.quantile_score,
                    experimental_min=item.experimental_min,
                    experimental_median=item.experimental_median,
                    experimental_max=item.experimental_max,
                    model_mse=item.model_mse,
                    model_corr=item.model_corr,
                    transcr_ccle_neigh=item.transcr_ccle_neigh,
                    transcr_ccle_neigh_celllinename=item.transcr_ccle_neigh_celllinename,
                    transcr_ccle_neigh_oncotree=item.transcr_ccle_neigh_oncotree,
                    response_ccle_neigh=item.response_ccle_neigh,
                    response_ccle_neigh_celllinename=item.response_ccle_neigh_celllinename,
                    response_ccle_neigh_oncotree=item.response_ccle_neigh_oncotree,
                    transcr_tcga_neigh=item.transcr_tcga_neigh,
                    transcr_tcga_neigh_diagnosis=item.transcr_tcga_neigh_diagnosis,
                    transcr_tcga_neigh_site=item.transcr_tcga_neigh_site,
                    response_tcga_neigh=item.response_tcga_neigh,
                    response_tcga_neigh_diagnosis=item.response_tcga_neigh_diagnosis,
                    response_tcga_neigh_site=item.response_tcga_neigh_site,
                    putative_target=item.putative_target,
                    top_local_shap_genes=item.top_local_shap_genes,
                    recovered_target=item.recovered_target
                )
                final_data.append(prism_item)

        except OperationalError:
            db.rollback()
            db.close()

            # Attempt reconnection and retry the operation
            db = DBSession()
            query_gdsc = db.query(models.Gdsc).limit(10)
            query_prism = db.query(models.Prism).limit(10)

            data_gdsc = query_gdsc.all()
            data_prism = query_prism.all()

            for item in data_gdsc:
                gdsc_item = schemas.Gdsc(
                    gdsc_id=item.gdsc_id,
                    drug_name=item.drug_name,
                    drug_id=item.drug_id,
                    source=item.source,
                    sample_index=item.sample_index,
                    predictions=item.predictions,
                    predictions_std=item.predictions_std,
                    quantile_score=item.quantile_score,
                    experimental_min=item.experimental_min,
                    experimental_median=item.experimental_median,
                    experimental_max=item.experimental_max,
                    model_mse=item.model_mse,
                    model_corr=item.model_corr,
                    transcr_ccle_neigh=item.transcr_ccle_neigh,
                    transcr_ccle_neigh_celllinename=item.transcr_ccle_neigh_celllinename,
                    transcr_ccle_neigh_oncotree=item.transcr_ccle_neigh_oncotree,
                    response_ccle_neigh=item.response_ccle_neigh,
                    response_ccle_neigh_celllinename=item.response_ccle_neigh_celllinename,
                    response_ccle_neigh_oncotree=item.response_ccle_neigh_oncotree,
                    transcr_tcga_neigh=item.transcr_tcga_neigh,
                    transcr_tcga_neigh_diagnosis=item.transcr_tcga_neigh_diagnosis,
                    transcr_tcga_neigh_site=item.transcr_tcga_neigh_site,
                    response_tcga_neigh=item.response_tcga_neigh,
                    response_tcga_neigh_diagnosis=item.response_tcga_neigh_diagnosis,
                    response_tcga_neigh_site=item.response_tcga_neigh_site,
                    putative_target=item.putative_target,
                    top_local_shap_genes=item.top_local_shap_genes,
                    recovered_target=item.recovered_target
                )
                final_data.append(gdsc_item)

            for item in data_prism:
                prism_item = schemas.Prism(
                    prism_id=item.prism_id,
                    drug_name=item.drug_name,
                    drug_id=item.drug_id,
                    source=item.source,
                    sample_index=item.sample_index,
                    predictions=item.predictions,
                    predictions_std=item.predictions_std,
                    quantile_score=item.quantile_score,
                    experimental_min=item.experimental_min,
                    experimental_median=item.experimental_median,
                    experimental_max=item.experimental_max,
                    model_mse=item.model_mse,
                    model_corr=item.model_corr,
                    transcr_ccle_neigh=item.transcr_ccle_neigh,
                    transcr_ccle_neigh_celllinename=item.transcr_ccle_neigh_celllinename,
                    transcr_ccle_neigh_oncotree=item.transcr_ccle_neigh_oncotree,
                    response_ccle_neigh=item.response_ccle_neigh,
                    response_ccle_neigh_celllinename=item.response_ccle_neigh_celllinename,
                    response_ccle_neigh_oncotree=item.response_ccle_neigh_oncotree,
                    transcr_tcga_neigh=item.transcr_tcga_neigh,
                    transcr_tcga_neigh_diagnosis=item.transcr_tcga_neigh_diagnosis,
                    transcr_tcga_neigh_site=item.transcr_tcga_neigh_site,
                    response_tcga_neigh=item.response_tcga_neigh,
                    response_tcga_neigh_diagnosis=item.response_tcga_neigh_diagnosis,
                    response_tcga_neigh_site=item.response_tcga_neigh_site,
                    putative_target=item.putative_target,
                    top_local_shap_genes=item.top_local_shap_genes,
                    recovered_target=item.recovered_target
                )
                final_data.append(prism_item)

        finally:
            db.close()

        return final_data

    @staticmethod
    def get_distribution(task_id: str, dic_type: str, dataset: str, key: str) -> schemas.Task:
        task = worker.load_numpy_key(task_id, dic_type, dataset, key)
        return schemas.Task(task_id=task_id, status="SUCCESS", result=task, type="analysis")

    @staticmethod
    def get_heatmap(task_id: str, top: int, dataset: str) -> schemas.Task:

        # Read the three columns the heatmap needs, instead of the whole task result
        heatmap_df = read_heatmap_frame(task_id, dataset)

        if heatmap_df is None or heatmap_df.empty:
            return schemas.Task(task_id=task_id, status="SUCCESS", result="", type="analysis")

        dataset_upper = dataset.upper()

        processed_data = worker.preprocess_heatmap_data(heatmap_df, dataset)

        heatmap_df = processed_data['heatmap_data'].reset_index()
        heatmap_standardized_df = processed_data['standardized_heatmap'].reset_index()

        heatmap_json, heatmap_height = worker.draw_heatmap(heatmap_df, dataset_upper, top)
        heatmap_standardized_json, heatmap_standardized_height = worker.draw_heatmap(
            heatmap_standardized_df, dataset_upper, top
        )

        result = {
            "heatmap": {dataset_upper: {"data": heatmap_json, "height": heatmap_height}},
            "standardized_heatmap": {
                dataset_upper: {"data": heatmap_standardized_json, "height": heatmap_standardized_height}},
        }

        return schemas.Task(task_id=task_id, status="SUCCESS", result=result, type="analysis")

    @staticmethod
    def get_task(task_id: str) -> schemas.Task:

        task = worker.get_task(task_id)

        while not task.ready():
            return schemas.Task(task_id=task.state, status=task.info, result="", type="")

        task_type = "analysis" if "table" in task.result else "align"

        return schemas.Task(task_id=task.id, status=task.status, result=task.result, type=task_type)

    @staticmethod
    def get_results(task_id: str, step: str) -> schemas.Task:

        task = worker.get_task(task_id)

        while not task.ready():
            return schemas.Task(task_id=task.state, status=task.info, result="", type="")

        if isinstance(task.result, dict) and task.state != "FAILURE":

            task_type = "analysis" if "table" in task.result else "align"

            if task_type == "analysis":

                result = task.result.get(step)

            elif task_type == "align":

                result = task.result.get(step) if step == "umap" else ""

        else:
            task_type = ""
            result = ""

        return schemas.Task(task_id=task.id, status=task.status, result=result, type=task_type)

    @staticmethod
    def get_table_page(task_id: str, datasets: (List[str] | None) = None,
                       drugs: (List[str] | None) = None, offset: int = 0, limit: int = 5,
                       sort_field: Optional[str] = None, sort_order: int = 0) -> schemas.Task:
        """One page of the result table, with the row count of the current filter."""
        page = read_table_page(task_id, datasets, drugs, offset, limit, sort_field, sort_order)

        if page is None:
            return schemas.Task(task_id=task_id, status="NO TABLE", result="", type="analysis")

        return schemas.Task(task_id=task_id, status="SUCCESS", result=page, type="analysis")

    @staticmethod
    def get_table_filters(task_id: str, datasets: (List[str] | None) = None) -> schemas.Task:
        """Every dataset of a task, the drugs of the chosen ones, and the row count."""
        filters = read_table_filters(task_id, datasets)

        if filters is None:
            return schemas.Task(task_id=task_id, status="NO TABLE", result="", type="analysis")

        return schemas.Task(task_id=task_id, status="SUCCESS", result=filters, type="analysis")


class MutationResolver:
    @staticmethod
    async def run_analysis(file: Upload, datasets: List[str], datatype: str) -> schemas.Task:

        try:

            # Access the file data as a string (UTF-8 encoded)
            contents = await file.read()

            # Decoding the bytes to string and converting to a StringIO object
            csv_data = contents.decode("utf-8")  # Decode bytes to string

            # Validate the datasets input
            valid_datasets = {"gdsc", "prism"}
            selected_datasets = set(datasets)
            if not selected_datasets.issubset(valid_datasets):
                raise ValueError(f"Invalid dataset selection: {selected_datasets - valid_datasets}")

            # Log the selected datasets
            print(f"Selected datasets for analysis: {selected_datasets}")

            # Delay execution of the analysis task using Celery
            task = worker.analysis.s(csv_data, list(selected_datasets), datatype).delay()

            # Return task metadata with initial status
            return schemas.Task(task_id=task.id, status='Data sending', result="", type="analysis")
        except Exception as e:
            # Handle potential errors during file saving or Celery invocation
            print(f"Error during analysis initiation: {e}")
            raise  # Re-raise the exception for further handling

    @staticmethod
    async def run_alignment(file: Upload, datatype: str) -> schemas.Task:
        try:

            # Access the file data as a string (UTF-8 encoded)
            contents = await file.read()

            # Decoding the bytes to string and converting to a StringIO object
            csv_data = contents.decode("utf-8")  # Decode bytes to string

            # Delay execution of the analysis task using Celery
            task = worker.alignment.s(csv_data, datatype).delay()

            # Return task metadata with initial status
            return schemas.Task(task_id=task.id, status='Data sending', result="", type="align")
        except Exception as e:
            # Handle potential errors during file saving or Celery invocation
            print(f"Error during analysis initiation: {e}")
            raise  # Re-raise the exception for further handling