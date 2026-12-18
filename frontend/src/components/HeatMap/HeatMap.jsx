import React, { useMemo, useRef, useState } from 'react';
import Plot from 'react-plotly.js';
// The same module react-plotly.js already loads, so the bundle does not grow
import Plotly from 'plotly.js/dist/plotly';
import { Button } from 'primereact/button';

// Beyond this the panel scrolls instead of growing with the page
const MAX_PANEL_HEIGHT = '75vh';

// A figure taller than this is already detailed enough; doubling it risks the
// canvas size limit of the browser
const SCALE_LIMIT = 2000;

const HeatMap = ({ jsonData, height }) => {

  const parsedData = useMemo(() => JSON.parse(jsonData), [jsonData]);
  const { data, layout } = parsedData;

  const graphDiv = useRef(null);
  const [saving, setSaving] = useState(false);

  const plotHeight = Number(height) || (layout && layout.height) || 600;
  const plotWidth = (layout && layout.width) || 1100;

  // Save what the figure holds, at its full size, not at the size on screen
  const download = async (format) => {
    if (!graphDiv.current) return;
    setSaving(true);
    try {
      await Plotly.downloadImage(graphDiv.current, {
        format,
        filename: 'heatmap',
        width: plotWidth,
        height: plotHeight,
        scale: format === 'png' && plotHeight <= SCALE_LIMIT ? 2 : 1
      });
    } catch (error) {
      console.error('Error saving the heatmap:', error);
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div className="mb-2" style={{ display: 'flex', justifyContent: 'flex-end' }}>
        <Button
          label="PNG"
          icon="pi pi-download"
          size="small"
          outlined
          loading={saving}
          style={{ marginRight: '8px' }}
          onClick={() => download('png')}
        />
        <Button
          label="SVG"
          icon="pi pi-download"
          size="small"
          outlined
          loading={saving}
          onClick={() => download('svg')}
        />
      </div>
      <div style={{ maxHeight: MAX_PANEL_HEIGHT, overflowY: 'auto', overflowX: 'hidden' }}>
        <Plot
          data={data}
          useResizeHandler={true}
          style={{ width: '100%', height: `${plotHeight}px` }}
          layout={layout}
          onInitialized={(figure, element) => { graphDiv.current = element; }}
          onUpdate={(figure, element) => { graphDiv.current = element; }}
        />
      </div>
    </>
  );
};

export default HeatMap;
