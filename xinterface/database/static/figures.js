// Author: Vito Foderà
// Created: 2026-12-19

// Figures of the pages, drawn by plotly.js from the data that the server gives (plots.py).

'use strict';

const LAYOUT = {
  font: {family: 'system-ui, sans-serif', size: 13, color: '#191919'},
  margin: {l: 70, r: 20, t: 34, b: 50},
  legend: {orientation: 'h', x: 0, y: 1.01, yanchor: 'bottom'},
  hoverlabel: {bgcolor: '#ffffff', bordercolor: '#b0b0b0', font: {color: '#191919'}},
};
const AXIS = {
  gridcolor: '#e7e7e7', linecolor: '#b0b0b0', tickcolor: '#b0b0b0', ticks: 'outside',
  zeroline: false, automargin: true,
};

async function drawFigures(element) {
  if (typeof Plotly === 'undefined') {
    element.textContent = 'The figures need a connection to cdn.jsdelivr.net.';
    return;
  }
  element.textContent = 'Drawing…';
  const answer = await fetch(element.dataset.figure);
  if (!answer.ok) {
    element.textContent = 'This figure could not be drawn: see the terminal of xinterface view.';
    return;
  }
  const figures = await answer.json();
  element.textContent = '';
  // Every place first: a figure takes the width that its place has when it is drawn.
  const places = figures.map(() => element.appendChild(document.createElement('div')));
  for (const [n, {data, layout}] of figures.entries()) {
    const place = places[n];
    await Plotly.newPlot(place, data, {
      ...LAYOUT, ...layout,
      xaxis: {...AXIS, ...layout.xaxis}, yaxis: {...AXIS, ...layout.yaxis},
    }, {responsive: true, displaylogo: false, toImageButtonOptions: {scale: 4}});
    place.on('plotly_click', ({points}) => {
      const values = [points[0].customdata].flat();
      const address = values.find((value) => typeof value === 'string' && value.startsWith('/'));
      if (address) {
        location.href = address;
      } else if (Number.isInteger(values[0])) {
        // A step of a relaxation: structure.js shows it.
        document.dispatchEvent(new CustomEvent('relaxation-step', {detail: values[0]}));
      }
    });
  }
}

document.querySelectorAll('[data-figure]').forEach(drawFigures);
