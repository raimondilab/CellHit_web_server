import React, { useState } from "react";
import { Helmet } from 'react-helmet';
import Header from '../../components/Header/Header';
import Footer from '../../components/Footer/Footer';
import { useNavigate } from "react-router-dom";
import { Button } from 'primereact/button';
import axios from 'axios';
import Swal from 'sweetalert2';
import { Card } from 'primereact/card';


const HomePage = () => {

    const navigate = useNavigate();
    const [loading, setLoading] = useState(false);

    // Function to send form data to the API
    async function sendExploreData() {
        try {
            const query = {
                query: `
                    query getData {
                        databases {
                            __typename
                            ... on Gdsc {
                                gdscId
                                drugName
                                drugId
                                source
                                sampleIndex
                                predictions
                                predictionsStd
                                quantileScore
                                experimentalMin
                                experimentalMedian
                                experimentalMax
                                transcrCcleNeigh
                                transcrCcleNeighCelllinename
                                transcrCcleNeighOncotree
                                responseCcleNeigh
                                responseCcleNeighCelllinename
                                responseCcleNeighOncotree
                                transcrTcgaNeigh
                                transcrTcgaNeighDiagnosis
                                transcrTcgaNeighSite
                                responseTcgaNeigh
                                responseTcgaNeighDiagnosis
                                responseTcgaNeighSite
                                putativeTarget
                                topLocalShapGenes
                                recoveredTarget
                            }
                            ... on Prism {
                                __typename
                                prismId
                                drugName
                                drugId
                                source
                                sampleIndex
                                predictions
                                predictionsStd
                                quantileScore
                                experimentalMin
                                experimentalMedian
                                experimentalMax
                                transcrCcleNeigh
                                transcrCcleNeighCelllinename
                                transcrCcleNeighOncotree
                                responseCcleNeigh
                                responseCcleNeighCelllinename
                                responseCcleNeighOncotree
                                transcrTcgaNeigh
                                transcrTcgaNeighDiagnosis
                                transcrTcgaNeighSite
                                responseTcgaNeigh
                                responseTcgaNeighDiagnosis
                                responseTcgaNeighSite
                                putativeTarget
                                topLocalShapGenes
                                recoveredTarget
                            }
                        }
                    }
                `
            };

            let navigateData = null;
            const apiUrl = 'https://api.cellhit.bioinfolab.sns.it/graphql';

            navigateData = await axios.post(apiUrl, query);

            if (!navigateData) {
                setLoading(false);
                Swal.fire({
                    icon: "info",
                    text: "No results found!"
                });
                return;
            } else if (navigateData.data.errors) {
                setLoading(false);
                Swal.fire({
                    icon: "error",
                    text: "Oops... \n An error has occurred!"
                });
                return;
            } else if (navigateData) {
                setLoading(false);
                navigate("/explore/", { state: { 'data': navigateData.data } });
            }
        } catch (error) {
            setLoading(false);
            Swal.fire({
                icon: "error",
                text: error.message
            });
        }
    }

    const load = () => {
        setLoading(true);
        sendExploreData();
    };

    // Navigate to run page
    const runPage = () =>{
         navigate("/analysis/");
    };

    return (
        <>
            <Helmet>
                <title>CellHit | Home</title>
            </Helmet>
            <Header />
            <section className="py-1" id="home">
                <div className="container d-flex align-items-center justify-content-center min-vh-100 text-center">
                    {/* w-100 keeps the row from taking its width from its own content:
                        without it the image width depends on the image, and the block
                        still moves when the image arrives */}
                    <div className="row align-items-center w-100">
                        <div className="col">
                            {/* width and height let the browser keep the space before the
                                image arrives, so the centred block does not jump */}
                            <img src="/assets/images/1.webp" alt="Database" className="img-fluid w-30"
                                 width="800" height="412" fetchpriority="high" decoding="async" />
                            <h1 className="display-2 fw-semi-bold lh-sm fs-4 fs-lg-6 fs-xxl-8">Discover CellHit</h1>
                            <p className="mb-4 fs-1 fs-lg-1 fs-xxl-2">
                                Interpretable models for drug-response prediction
                            </p>
                            <div className="mb-4">
                            <Button className="btn-example shadow-none me-3 mb-5"  loading={loading} onClick={load} label="Explore now&nbsp;">
                                <img alt="logo" src="/assets/images/resistance.webp" className="img-fluid btn-img"
                                     width="90" height="90" decoding="async"></img>
                            </Button>
                            <Button className="btn-run shadow-none mb-5"  label="Run CellHit&nbsp;" onClick={runPage}>
                                <img alt="logo" src="/assets/images/nanomedicine.webp" className="img-fluid btn-img"
                                     width="90" height="90" decoding="async"></img>
                            </Button>
                            <p className="mb-2 fs--1 fst-italic">
                                This website is free and open to all users. No login is required, and it does not use cookies
                            </p>
                            <p className="mb-4 fs--1 fst-italic">
                             This work is licensed under CC BY 4.0 &nbsp;
    <a
        href="https://creativecommons.org/licenses/by/4.0/ "
        target="_blank"
        rel="license noopener noreferrer"
    >
        {/* Served from here, not from mirrors.creativecommons.org: a third host costs a
            DNS lookup and a TLS handshake before two icons of a couple of kilobytes.
            The box is 22 by 22 with objectFit contain, so the space is held whatever
            the proportions of the file are. */}
        <img
            style={{ height: '22px', width: '22px', objectFit: 'contain',
                     marginLeft: '3px', verticalAlign: 'text-bottom' }}
            src="/assets/images/cc.svg"
            alt="CC"
            decoding="async"
        />
        <img
            style={{ height: '22px', width: '22px', objectFit: 'contain',
                     marginLeft: '3px', verticalAlign: 'text-bottom' }}
            src="/assets/images/by.svg"
            alt="BY"
            decoding="async"
        />

    </a>
</p>

                            </div>
                        </div>
                    </div>
                </div>
            </section>
            <Footer />
        </>
    );
};

export default HomePage;