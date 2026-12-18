from scipy.stats import percentileofscore
import numpy as np
import pandas as pd


def percentile_rank(sorted_values, scores):
    """scipy.stats.percentileofscore(values, score, kind='rank') for many scores at once.

    For one score scipy counts the values strictly below it (left) and the values below
    or equal to it (right), then returns (left + right + 1 if there is a tie) * 50 / n.

    Args:
        sorted_values (np.ndarray): the distribution, already sorted
        scores (np.ndarray): the scores to place in that distribution

    Returns:
        np.ndarray: the percentile of each score
    """
    n = sorted_values.size
    left = np.searchsorted(sorted_values, scores, side='left')
    right = np.searchsorted(sorted_values, scores, side='right')
    # same order of operations as scipy, so the result is identical to the last bit
    return (left + right + (right > left)) * (50.0 / n)


class QuantileScoreComputer(object):

    def __init__(self, metadata,
                 cell_col='DepMapID', drug_col='DrugID', score_col='Predictions'):

        # -- cell distributions --
        temp = metadata[[cell_col, score_col]]
        temp = temp.groupby(cell_col)[score_col].agg(list)

        temp_dict = temp.to_dict()
        self.distrib_cells = {key: np.array(temp_dict[key]) for key in temp.index}

        # -- drug distributions --
        temp = metadata[[drug_col, score_col]]
        temp = temp.groupby(drug_col)[score_col].agg(list)

        temp_dict = temp.to_dict()
        self.distrib_drugs = {key: np.array(temp_dict[key]) for key in temp.index}

    def compute_score(self, drug, cell, score):

        # efficacy
        efficacy = 1 - (percentileofscore(self.distrib_cells[cell], score) * 0.01)

        # selectivity
        selectivity = 1 - (percentileofscore(self.distrib_drugs[drug], score) * 0.01)

        # score as harmonic mean of efficacy and selectivity
        score = 2 * (efficacy * selectivity) / (efficacy + selectivity)

        return score

    def _percentiles_by_group(self, keys, scores, distributions, what):
        """Percentile of every score in the distribution of its own cell or drug.

        Rows are grouped by key, so each distribution is sorted once and all its rows
        are placed in a single vectorised pass.

        Args:
            keys (pd.Series): cell or drug of each row
            scores (np.ndarray): score of each row
            distributions (dict): distribution of each key
            what (str): 'cell' or 'drug', used in the error message

        Returns:
            np.ndarray: the percentile of each row
        """
        keys = pd.Series(np.asarray(keys)).reset_index(drop=True)
        out = np.full(len(keys), np.nan)

        for key, positions in keys.groupby(keys, sort=False).indices.items():
            if key not in distributions:
                raise KeyError(f"No {what} distribution for {key!r}")
            distribution = np.sort(np.asarray(distributions[key], dtype=float))
            out[positions] = percentile_rank(distribution, scores[positions])

        return out

    def parallel_compute_score(self, df,
                               drug_col='DrugID', cell_col='DepMapID', score_col='Predictions',
                               score_col_out='QuantileScore',
                               n_jobs=-1):
        """Quantile score of every row, computed in a vectorised way.

        Args:
            n_jobs: kept for compatibility with the previous signature; it is not used

        Returns:
            pd.Series: the quantile score, also written into df[score_col_out]
        """
        scores = df[score_col].to_numpy(dtype=float)

        efficacy = 1 - (self._percentiles_by_group(df[cell_col], scores, self.distrib_cells, 'cell') * 0.01)
        selectivity = 1 - (self._percentiles_by_group(df[drug_col], scores, self.distrib_drugs, 'drug') * 0.01)

        # harmonic mean of efficacy and selectivity; when both are zero (the score is the
        # maximum of its own cell and of its own drug) the result is NaN, as before
        with np.errstate(invalid='ignore', divide='ignore'):
            score = 2 * (efficacy * selectivity) / (efficacy + selectivity)

        df[score_col_out] = score
        return df[score_col_out]

    def compute_drug_score(self, drug, score, return_distrib=False):
        score = 1 - (percentileofscore(self.distrib_drugs[drug], score) * 0.01)
        if return_distrib:
            return score, self.distrib_drugs[drug]
        else:
            return score

    def compute_cell_score(self, cell, score, return_distrib=False):
        score = 1 - (percentileofscore(self.distrib_cells[cell], score) * 0.01)
        if return_distrib:
            return score, self.distrib_cells[cell]
        else:
            return score

    def add_cells(self, cells,
                  cell_col='DepMapID', score_col='Predictions'):

        temp = cells[[cell_col, score_col]]
        temp = temp.groupby(cell_col)[score_col].agg(list)

        temp_dict = temp.to_dict()
        # transform to numpy arrays
        temp_dict = {key: np.array(temp_dict[key]) for key in temp_dict.keys()}
        self.distrib_cells = {**self.distrib_cells, **temp_dict}

    def save(self, filepath):
        """Save the QuantileScoreComputer object to a file using numpy.

        Args:
            filepath (str): Path where to save the object
        """
        save_dict = {
            'distrib_cells': self.distrib_cells,
            'distrib_drugs': self.distrib_drugs
        }
        np.save(filepath, save_dict)

    @classmethod
    def load(cls, filepath):
        """Load a QuantileScoreComputer object from a file.

        Args:
            filepath (str): Path to the saved object

        Returns:
            QuantileScoreComputer: Loaded object
        """
        load_dict = np.load(filepath, allow_pickle=True).item()

        obj = cls.__new__(cls)
        obj.distrib_cells = load_dict['distrib_cells']
        obj.distrib_drugs = load_dict['distrib_drugs']
        return obj