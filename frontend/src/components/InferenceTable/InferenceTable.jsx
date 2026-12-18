import React, { useState, useEffect } from 'react';
import { Button } from 'primereact/button';
import { DataTable } from 'primereact/datatable';
import { Column } from 'primereact/column';
import { MultiSelect } from 'primereact/multiselect';
import 'primeicons/primeicons.css';
import Swal from 'sweetalert2';
import { saveAs } from 'file-saver';
import { getTablePage, getTableFilters } from '../../ApiFunctions.js';

// Rows shown at a time; the table asks the server for one page of this size
const PAGE_SIZE = 5;

// Most rows the server returns in one call, which is what an export may take
const EXPORT_MAX = 50000;

const columnsDefault = [
    { field: 'DrugName', header: 'DrugName' },
    { field: 'index', header: 'index' },
    { field: 'prediction', header: 'prediction' },
    { field: 'std', header: 'std' },
    { field: 'QuantileScore', header: 'QuantileScore' },
    { field: 'PutativeTarget', header: 'PutativeTarget' },
    { field: 'TopGenes', header: 'TopGenes' },
    { field: 'ShapPos', header: 'ShapPos' },
    { field: 'ShapNeg', header: 'ShapNeg' }
];

// Add the ShapPos / ShapNeg text columns to the rows of one page
const prepareRows = (rows) => rows.map((row) => {
    const prepared = { ...row };
    delete prepared["__typename"];
    if (prepared.DrugName) prepared.DrugName = String(prepared.DrugName).toUpperCase();

    const posKeys = [];
    const negKeys = [];
    if (prepared.ShapDictionary && typeof prepared.ShapDictionary === 'object') {
        for (const [key, value] of Object.entries(prepared.ShapDictionary)) {
            if (typeof value === 'number') {
                if (value > 0) posKeys.push(`${key}:${value.toExponential(2)}`);
                else if (value < 0) negKeys.push(`${key}:${value.toExponential(2)}`);
            }
        }
    }
    prepared.ShapPos = posKeys.join(',');
    prepared.ShapNeg = negKeys.join(',');
    return prepared;
});

const InferenceTable = ({
    task,
    setShapData,
    setDrugKey,
    setCellKey,
    setPredictedValue,
    setTitleDrug,
    setCellDatabase
}) => {

    const [rows, setRows] = useState([]);
    const [totalRecords, setTotalRecords] = useState(0);
    const [first, setFirst] = useState(0);
    const [loading, setLoading] = useState(false);
    const [exporting, setExporting] = useState(false);

    const [sortField, setSortField] = useState(null);
    const [sortOrder, setSortOrder] = useState(0);

    const [datasetOptions, setDatasetOptions] = useState([]);
    const [drugOptions, setDrugOptions] = useState([]);
    const [selectedDatasets, setSelectedDatasets] = useState([]);
    const [selectedDrugs, setSelectedDrugs] = useState([]);

    const [columns, setColumns] = useState([]);
    const [visibleColumns, setVisibleColumns] = useState(columnsDefault);
    const [selectedRow, setSelectedRow] = useState(null);

    // Filter options: every dataset of the task, and the drugs of the chosen ones
    useEffect(() => {
        let cancelled = false;

        const loadFilters = async () => {
            const filters = await getTableFilters(task, selectedDatasets);
            if (cancelled || !filters) return;

            setDatasetOptions((filters.datasets || [])
                .map(dataset => ({ label: dataset, value: dataset }))
                .sort((a, b) => a.label.localeCompare(b.label)));

            const drugs = filters.drugs || [];
            setDrugOptions(drugs
                .map(drug => ({ label: String(drug).toUpperCase(), value: drug }))
                .sort((a, b) => a.label.localeCompare(b.label)));

            // Drop drugs the chosen datasets no longer offer
            setSelectedDrugs(previous => previous.filter(drug => drugs.includes(drug)));
        };

        loadFilters();
        return () => { cancelled = true; };
    }, [task, selectedDatasets]);

    // One page, whenever the page, the sorting or a filter changes
    useEffect(() => {
        let cancelled = false;

        const loadPage = async () => {
            setLoading(true);
            const page = await getTablePage(task, {
                datasets: selectedDatasets,
                drugs: selectedDrugs,
                offset: first,
                limit: PAGE_SIZE,
                sortField,
                sortOrder
            });
            if (cancelled) return;

            const loaded = page ? prepareRows(page.rows || []) : [];
            setRows(loaded);
            setTotalRecords(page ? page.total : 0);

            // The column list comes from the first page that arrives and then stays put
            if (loaded.length > 0) {
                setColumns(previous => previous.length > 0 ? previous
                    : Object.keys(loaded[0])
                        .filter(col => col && col !== 'ShapDictionary')
                        .map(col => ({ field: col, header: col })));
            }

            setLoading(false);
        };

        loadPage();
        return () => { cancelled = true; };
    }, [task, selectedDatasets, selectedDrugs, first, sortField, sortOrder]);

    const multiSelectOptions = columns.map(col => ({ label: col.header, value: col.field }));

    const onDatasetChange = (event) => {
        setSelectedDatasets(event.value);
        setFirst(0);
    };

    const onDrugChange = (event) => {
        setSelectedDrugs(event.value);
        setFirst(0);
    };

    const onPage = (event) => {
        setFirst(event.first);
    };

    const onSort = (event) => {
        setSortField(event.sortField || null);
        setSortOrder(event.sortOrder || 0);
        setFirst(0);
    };

    const onColumnToggle = (event) => {
        const selectedFieldNames = event.value;
        setVisibleColumns(columns.filter(col => selectedFieldNames.includes(col.field)));
    };

    const onRowClick = (e) => {
        const clickedRow = e.data;
        if (clickedRow && clickedRow.ShapDictionary) {
            setShapData(clickedRow.ShapDictionary);
            setCellKey(clickedRow.index);
            setDrugKey(clickedRow.DrugID);
            setPredictedValue(clickedRow.prediction);
            setTitleDrug(clickedRow.DrugName);
            setCellDatabase(clickedRow.dataset);
        }
        setSelectedRow(clickedRow);
    };

    const getRowClass = (rowData) => {
        return rowData === selectedRow ? 'highlighted-row' : '';
    };

    const getUniquePatients = (data) => {
        const seen = new Set();
        return data.filter(item => {
            if (seen.has(item.index)) return false;
            seen.add(item.index);
            return true;
        });
    };

    // Every row of the current filter, which is what the three exports work on
    const fetchFilteredRows = async () => {
        if (totalRecords > EXPORT_MAX) {
            Swal.fire({
                icon: 'warning',
                title: 'Too many rows to export',
                html: `
                    <p>The current filter holds <strong>${totalRecords}</strong> rows.</p>
                    <p>Please apply the <strong>Drug</strong> filter first, then export.</p>
                `,
                confirmButtonText: 'OK'
            });
            return null;
        }

        setExporting(true);
        const page = await getTablePage(task, {
            datasets: selectedDatasets,
            drugs: selectedDrugs,
            offset: 0,
            limit: EXPORT_MAX,
            sortField,
            sortOrder
        });
        setExporting(false);

        if (!page || !page.rows || page.rows.length === 0) return null;
        return prepareRows(page.rows);
    };

    const exportNotice = (data) => {
        const uniquePatients = getUniquePatients(data);
        const firstVisibleDrug = data.find(item => item.DrugName)?.DrugName || 'Unknown';
        return { uniquePatients, firstVisibleDrug };
    };

    const exportCsv = async () => {
        const data = await fetchFilteredRows();
        if (!data) return;

        const escape = (value) => {
            const text = value === null || value === undefined ? '' : String(value);
            return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
        };

        const lines = [visibleColumns.map(col => escape(col.header)).join(',')];
        data.forEach(row => {
            lines.push(visibleColumns.map(col => escape(row[col.field])).join(','));
        });

        const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' });
        saveAs(blob, 'data_export.csv');
    };

    const exportExcel = async () => {
        const data = await fetchFilteredRows();
        if (!data) return;

        const xlsx = await import('xlsx');
        const { uniquePatients, firstVisibleDrug } = exportNotice(data);

        Swal.fire({
            icon: 'info',
            title: 'Excel Export Notice',
            html: `
                <p>A total of <strong>${uniquePatients.length}</strong> patient rows (based on <code>index</code>) for <strong>${firstVisibleDrug}</strong> will be exported. </p>
                <p>If you want to export data for another drug, please apply the <strong>Drug</strong> filter first.</p>
            `,
            confirmButtonText: 'OK'
        }).then(() => {
            const worksheet = xlsx.utils.json_to_sheet(uniquePatients);
            const workbook = { Sheets: { data: worksheet }, SheetNames: ['data'] };
            const excelBuffer = xlsx.write(workbook, { bookType: 'xlsx', type: 'array' });
            const blob = new Blob([excelBuffer], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' });
            saveAs(blob, 'data_export.xlsx');
        });
    };

    const exportPdf = async () => {
        const data = await fetchFilteredRows();
        if (!data) return;

        const { uniquePatients, firstVisibleDrug } = exportNotice(data);

        Swal.fire({
            icon: 'info',
            title: 'PDF Export Notice',
            html: `
                <p>A total of <strong>${uniquePatients.length}</strong> patient rows (based on <code>index</code>) for <strong>${firstVisibleDrug}</strong> will be exported. </p>
                <p>If you want to export data for another drug, please apply the <strong>Drug</strong> filter first.</p>
            `,
            confirmButtonText: 'OK'
        }).then(() => {
            setTimeout(() => {
                import('jspdf').then((jsPDF) => {
                    import('jspdf-autotable').then(() => {
                        const doc = new jsPDF.default('landscape', 'pt');
                        const formattedColumns = visibleColumns.map(col => ({
                            title: col.header,
                            dataKey: col.field
                        }));
                        doc.autoTable({
                            columns: formattedColumns,
                            body: uniquePatients,
                            styles: { fontSize: 8 }, // reduce font size
                            margin: { top: 50 }
                        });
                        doc.save('data.pdf');
                    });
                });
            }, 100); // Defer execution
        });
    };

    const handleClick = () => {
        navigator.clipboard.writeText(window.location.href);
    };

    const handleResetData = () => {
        setSelectedRow(null);
        setShapData();
    };

    const dynamicColumns = visibleColumns.map((col) => (
        <Column
            key={col.field}
            field={col.field}
            header={col.header}
            sortable
            className="nobreak"
            body={(rowData) => {
                const value = rowData[col.field];
                if (col.field === "DrugName" && typeof value === "string") {
                    return value.toUpperCase();
                }
                return typeof value === "number" ? value.toExponential(2) : value;
            }}
        />
    ));

    const header = (
        <div className="row align-items-center">
            <div className="col">
                <div className="flex justify-content-end">
                    <MultiSelect
                        value={selectedDatasets}
                        options={datasetOptions}
                        onChange={onDatasetChange}
                        optionLabel="label"
                        optionValue="value"
                        display="chip"
                        placeholder="Filter by dataset"
                        style={{ width: '200px', marginRight: '10px' }}
                    />
                    <MultiSelect
                        value={selectedDrugs}
                        options={drugOptions}
                        onChange={onDrugChange}
                        optionLabel="label"
                        optionValue="value"
                        display="chip"
                        filter
                        placeholder="Filter by drug"
                        style={{ width: '200px', marginRight: '10px' }}
                    />
                </div>
            </div>
            <div className="col" style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end' }}>
                <Button type="button" icon="pi pi-replay" text className="p-button-rounded p-mr-2" onClick={handleResetData} tooltip="Unselect row" />
                <MultiSelect
                    value={visibleColumns.map(col => col.field)}
                    options={multiSelectOptions}
                    onChange={onColumnToggle}
                    optionLabel="label"
                    optionValue="value"
                    placeholder="Select columns"
                    display="chip"
                    style={{ width: '200px', marginRight: '10px' }}
                />
                <Button icon="pi pi-file" className="p-button-rounded p-mr-2" loading={exporting} onClick={exportCsv} />
                <Button icon="pi pi-file-excel" className="p-button-success p-button-rounded p-mr-2" loading={exporting} onClick={exportExcel} />
                <Button icon="pi pi-file-pdf" className="p-button-warning p-button-rounded" loading={exporting} onClick={exportPdf} />
                <Button icon="pi pi-link" severity="help" className="p-button-rounded p-mr-2" onClick={handleClick} />
            </div>
        </div>
    );

    return (
        <DataTable
            value={rows}
            lazy
            paginator
            first={first}
            rows={PAGE_SIZE}
            totalRecords={totalRecords}
            onPage={onPage}
            onSort={onSort}
            sortField={sortField}
            sortOrder={sortOrder}
            loading={loading}
            emptyMessage="No inference found."
            removableSort
            header={header}
            rowClassName={getRowClass}
            onRowClick={onRowClick}
            className="inference"
            tableStyle={{ minWidth: '50rem' }}
        >
            {dynamicColumns}
        </DataTable>
    );
};

export default InferenceTable;
