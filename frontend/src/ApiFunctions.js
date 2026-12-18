import axios from 'axios';
import Swal from 'sweetalert2';

// Get task results
export async function getTaskResultsStep(task, step) {

    try {
        const query = {
            query: `
                query getResults {
                    getResults (taskId: "${task}", step: "${step}") {
                        taskId
                        status
                        result
                    }
                }
            `
        };

        const apiUrl = 'https://api.cellhit.bioinfolab.sns.it/graphql';
        const taskData = await axios.post(apiUrl, query);

        if (!taskData.data.data || taskData.data.errors) {
            Swal.fire({
                icon: "error",
                text: "Oops... An error has occurred!"
            });
        } else if (taskData) {

            const taskID = taskData.data.data.getResults.taskId;
            const newStatus = taskData.data.data.getResults.status;
            const result = taskData.data.data.getResults.result;

            if (newStatus === "SUCCESS" && task === taskID && result) {
                return result;
            }
        }
    } catch (error) {
        Swal.fire({
            icon: "error",
            text: error.message
        });
    }

    return null;
}


// Get task results - Distribution data (drugs and cells)
export async function getDistribution(task, dicType, dataset, key) {

    try {
        const query = {
            query: `
                query getDistribution {
                    getDistribution (taskId: "${task}", dicType: "${dicType}", dataset: "${dataset}", key: "${key}" ) {
                        taskId
                        status
                        result
                    }
                }
            `
        };

        const apiUrl = 'https://api.cellhit.bioinfolab.sns.it/graphql';
        const taskData = await axios.post(apiUrl, query);

        if (!taskData.data.data || taskData.data.errors) {
            Swal.fire({
                icon: "error",
                text: "Oops... An error has occurred!"
            });
        } else if (taskData) {

            const taskID = taskData.data.data.getDistribution.taskId;
            const newStatus = taskData.data.data.getDistribution.status;
            const result = taskData.data.data.getDistribution.result;


            if (newStatus === "SUCCESS" && task === taskID && result) {
                return result;
            }
        }
    } catch (error) {
        Swal.fire({
            icon: "error",
            text: error.message
        });
    }

    return null;
}



// Get the filters of a task's result table: every dataset, and the drugs of the chosen ones
export async function getTableFilters(task, datasets) {

    try {
        // Variables, not text, because a drug name may hold quotes, spaces or brackets
        const query = {
            query: `
                query getTableFilters($taskId: String!, $datasets: [String!]) {
                    getTableFilters (taskId: $taskId, datasets: $datasets) {
                        taskId
                        status
                        result
                    }
                }
            `,
            variables: {
                taskId: task,
                datasets: datasets && datasets.length > 0 ? datasets : null
            }
        };

        const apiUrl = 'https://api.cellhit.bioinfolab.sns.it/graphql';
        const taskData = await axios.post(apiUrl, query);

        if (!taskData.data.data || taskData.data.errors) {
            Swal.fire({
                icon: "error",
                text: "Oops... An error has occurred!"
            });
        } else if (taskData) {

            const taskID = taskData.data.data.getTableFilters.taskId;
            const newStatus = taskData.data.data.getTableFilters.status;
            const result = taskData.data.data.getTableFilters.result;

            if (newStatus === "SUCCESS" && task === taskID && result) {
                return result;
            }
        }
    } catch (error) {
        Swal.fire({
            icon: "error",
            text: error.message
        });
    }

    return null;
}


// Get one page of a task's result table, with the row count of the current filter
export async function getTablePage(task, options) {

    const { datasets, drugs, offset, limit, sortField, sortOrder } = options || {};

    try {
        const query = {
            query: `
                query getTablePage($taskId: String!, $datasets: [String!], $drugs: [String!],
                                   $offset: Int!, $limit: Int!, $sortField: String, $sortOrder: Int!) {
                    getTablePage (taskId: $taskId, datasets: $datasets, drugs: $drugs,
                                  offset: $offset, limit: $limit,
                                  sortField: $sortField, sortOrder: $sortOrder) {
                        taskId
                        status
                        result
                    }
                }
            `,
            variables: {
                taskId: task,
                datasets: datasets && datasets.length > 0 ? datasets : null,
                drugs: drugs && drugs.length > 0 ? drugs : null,
                offset: offset || 0,
                limit: limit || 5,
                sortField: sortField || null,
                sortOrder: sortOrder || 0
            }
        };

        const apiUrl = 'https://api.cellhit.bioinfolab.sns.it/graphql';
        const taskData = await axios.post(apiUrl, query);

        if (!taskData.data.data || taskData.data.errors) {
            Swal.fire({
                icon: "error",
                text: "Oops... An error has occurred!"
            });
        } else if (taskData) {

            const taskID = taskData.data.data.getTablePage.taskId;
            const newStatus = taskData.data.data.getTablePage.status;
            const result = taskData.data.data.getTablePage.result;

            if (newStatus === "SUCCESS" && task === taskID && result) {
                return result;
            }
        }
    } catch (error) {
        Swal.fire({
            icon: "error",
            text: error.message
        });
    }

    return null;
}


// Get task results - Heatmap base on top number
export async function getHeatmap(task, top, dataset) {

    try {
        const query = {
            query: `
                query getHeatmap {
                    getHeatmap (taskId: "${task}", top: ${top}, dataset: "${dataset}") {
                        taskId
                        status
                        result
                    }
                }
            `
        };

        const apiUrl = 'https://api.cellhit.bioinfolab.sns.it/graphql';
        const taskData = await axios.post(apiUrl, query);

        if (!taskData.data.data || taskData.data.errors) {
            Swal.fire({
                icon: "error",
                text: "Oops... An error has occurred!"
            });
        } else if (taskData) {

            const taskID = taskData.data.data.getHeatmap.taskId;
            const newStatus = taskData.data.data.getHeatmap.status;
            const result = taskData.data.data.getHeatmap.result;


            if (newStatus === "SUCCESS" && task === taskID && result) {
                return result;
            }
        }
    } catch (error) {
        Swal.fire({
            icon: "error",
            text: error.message
        });
    }

    return null;
}