// Author: Vito Foderà
// Created: 2026-12-19

// Structure of a row in three dimensions, drawn by 3Dmol.js from the data that the server gives
// (web.scene): the steps of a relaxation, the cell repeated, the atoms by element or by slab.

'use strict';

const SLABS = {0: ['', '#8a8a8a'], 1: ['bottom slab', '#257de0'], 2: ['top slab', '#f47230']};
const RADIUS = 0.85;  // of a sphere, in covalent radii
const H = Math.SQRT1_2;
// Rotations (quaternions x, y, z, w) that put z up, seen along y and along x, or look down z.
const VIEWS = {front: [-H, 0, 0, H], side: [-0.5, -0.5, -0.5, 0.5], top: [0, 0, 0, 1]};

async function showStructure(root) {
  const info = root.querySelector('.xi-atom');
  if (typeof $3Dmol === 'undefined') {
    info.textContent = 'The structure needs a connection to cdn.jsdelivr.net.';
    return;
  }
  const scene = await (await fetch(root.dataset.scene)).json();
  const help = info.textContent;
  const viewer = $3Dmol.createViewer(root.querySelector('.xi-canvas'),
                                     {backgroundColor: 'white', orthographic: true,
                                      disableFog: true});
  const state = {step: scene.frames.length - 1, cells: 1, colour: 'element'};
  const [a, b, c] = scene.cell;
  let picked = [];

  const colour = (atom) => state.colour === 'slab'
    ? SLABS[scene.slabs[atom.serial]][1] : scene.colours[atom.elem];

  function describe(atom) {
    const n = atom.serial;
    const parts = [`${atom.elem} ${n + 1}`, SLABS[scene.slabs[n]][0],
                   `x, y, z = ${[atom.x, atom.y, atom.z].map((v) => v.toFixed(3)).join(', ')} Å`];
    if (scene.fixed[n]) parts.push(`fixed along ${[...scene.fixed[n]].join(', ')}`);
    if (scene.moments) parts.push(`moment ${scene.moments[n].toFixed(2)} µB`);
    return parts.filter(Boolean).join('; ');
  }

  function pick(atom) {
    picked = picked.length === 1 ? [picked[0], atom] : [atom];
    draw();
  }

  function drawCell(positions) {
    // The atoms are in the middle of the cell, which is periodic along z.
    const heights = positions.map((position) => position[2]);
    const bottom = (Math.min(...heights) + Math.max(...heights) - c[2]) / 2;
    const corner = (i, j, k) => ({x: i * a[0] + j * b[0] + k * c[0],
                                  y: i * a[1] + j * b[1] + k * c[1],
                                  z: i * a[2] + j * b[2] + k * c[2] + bottom});
    for (const [i, j] of [[0, 0], [0, 1], [1, 0], [1, 1]]) {
      for (const [from, to] of [[[i, j, 0], [i, j, 1]], [[0, i, j], [1, i, j]],
                                [[i, 0, j], [i, 1, j]]]) {
        viewer.addLine({start: corner(...from), end: corner(...to), color: '#666666'});
      }
    }
  }

  function draw() {
    const view = viewer.getView();
    viewer.removeAllModels();
    viewer.removeAllShapes();
    const positions = scene.frames[state.step];
    const atoms = [];
    for (let i = 0; i < state.cells; i++) {
      for (let j = 0; j < state.cells; j++) {
        positions.forEach(([x, y, z], n) => atoms.push({
          elem: scene.symbols[n], serial: n, bonds: [], bondOrder: [],
          x: x + i * a[0] + j * b[0], y: y + i * a[1] + j * b[1], z: z + i * a[2] + j * b[2],
        }));
      }
    }
    const model = viewer.addModel();
    model.addAtoms(atoms);
    for (const [elem, radius] of Object.entries(scene.radii)) {
      model.setStyle({elem}, {sphere: {radius: RADIUS * radius, colorfunc: colour}});
    }
    model.setHoverable({}, true, (atom) => { info.textContent = describe(atom); }, report);
    model.setClickable({}, true, pick);
    drawCell(positions);
    for (const {x, y, z, elem} of picked) {
      viewer.addSphere({center: {x, y, z}, radius: RADIUS * scene.radii[elem] + 0.15,
                        color: '#f2a600', alpha: 0.6});
    }
    if (picked.length === 2) {
      viewer.addCylinder({start: picked[0], end: picked[1], radius: 0.08, color: '#191919'});
    }
    viewer.setView(view);
    viewer.render();
    report();
  }

  function report() {
    if (picked.length === 2) {
      const [p, q] = picked;
      const distance = Math.hypot(p.x - q.x, p.y - q.y, p.z - q.z);
      info.textContent = `${p.elem} ${p.serial + 1} – ${q.elem} ${q.serial + 1}: `
                         + `${distance.toFixed(3)} Å`;
    } else {
      info.textContent = picked.length ? `${describe(picked[0])}; click another atom` : help;
    }
  }

  function turn(name) {
    const view = viewer.getView();
    viewer.setView([...view.slice(0, 4), ...VIEWS[name]]);
    fit();
  }

  function fit() {
    viewer.zoomTo();
    viewer.zoom(1.35);  // zoomTo leaves room to rotate the whole cell
    viewer.render();
  }

  function legend() {
    const count = (values) => values.reduce((n, value) => n.set(value, (n.get(value) || 0) + 1),
                                            new Map());
    const items = state.colour === 'slab'
      ? [...count(scene.slabs)].map(([slab, n]) => [...SLABS[slab], n])
      : [...count(scene.symbols)].map(([elem, n]) => [elem, scene.colours[elem], n]);
    root.querySelector('.xi-legend').replaceChildren(...items.map(([name, shade, n]) => {
      const item = document.createElement('span');
      const dot = item.appendChild(document.createElement('i'));
      dot.style.background = shade;
      item.append(`${name} (${n})`);
      return item;
    }));
  }

  root.querySelectorAll('[data-view]').forEach((button) => {
    button.onclick = () => turn(button.dataset.view);
  });
  root.querySelectorAll('[data-set]').forEach((select) => {
    select.value = String(state[select.dataset.set]);
    select.onchange = () => {
      const name = select.dataset.set;
      state[name] = name === 'cells' ? Number(select.value) : select.value;
      picked = [];
      draw();
      legend();
      if (name === 'cells') fit();
    };
  });

  const steps = root.querySelector('.xi-steps');
  const slider = steps.querySelector('input');
  const play = steps.querySelector('[data-play]');
  let timer = null;

  function go(step) {
    state.step = step;
    slider.value = step;
    steps.querySelector('.xi-step-name').textContent = scene.names[step];
    picked = [];
    draw();
  }

  function stop() {
    clearInterval(timer);
    timer = null;
    play.textContent = 'play';
  }

  if (scene.frames.length > 1) {
    steps.hidden = false;
    slider.max = scene.frames.length - 1;
    slider.oninput = () => { stop(); go(Number(slider.value)); };
    play.onclick = () => {
      if (timer) { stop(); return; }
      if (state.step === scene.frames.length - 1) go(0);
      play.textContent = 'stop';
      timer = setInterval(() => {
        if (state.step < scene.frames.length - 1) go(state.step + 1); else stop();
      }, scene.frames.length > 2 ? 250 : 800);
    };
    document.addEventListener('relaxation-step', ({detail}) => {
      if (detail < scene.frames.length) { stop(); go(detail); root.scrollIntoView(); }
    });
  }
  go(state.step);
  legend();
  turn('front');
}

document.querySelectorAll('.xi-structure').forEach(showStructure);
