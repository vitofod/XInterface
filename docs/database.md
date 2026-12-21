# Local database for structure visualization

Open a run on your computer without transferring the full calculation tree. XInterface writes one ASE JSON file per system, for example `database/Ni111_Ni111.json`. The file includes structures, input text, calculation history and available results.

## Open a copy

On your workstation, activate the [XInterface environment](installation.md). Replace `cluster` and the remote path with your SSH host and run directory.

```bash
mkdir -p Ni_Ni/database
rsync -a cluster:/path/to/Ni_Ni/database/ Ni_Ni/database/
xinterface view Ni_Ni/database
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) on the same machine. Stop the viewer with **Ctrl+C**. If the port is occupied, use `xinterface view Ni_Ni/database --port 5017` and change the address accordingly.

The viewer accepts a run directory, a database folder or a single JSON file. Pass several paths to compare systems. To refresh the data, repeat the copy and reload the page.

## Trace a result to its structure

1. Open **Results** and select a point on the potential energy surface. Inspect the corresponding calculation.
2. Open **Structures** and filter with `step=pes`. Select a row to display the final structure or the prepared input if the calculation has yet to finish.
3. Choose **Colour by → slab**. Repeat the cell along a and b, select an ionic step and click two atoms to measure a distance. Download XYZ, CIF or JSON for further inspection.
4. In **Calculations**, follow the starting structure back to the preceding step. Use **Files** to inspect the configuration and the original analysis tables.

The browser loads Plotly and 3Dmol from a CDN. Tables remain useful without network access. The viewer reinterpolates the PES for display. Use the original analysis files for quantitative work.

## Query with ASE

From the copy of `Ni_Ni`, list the relaxed PES calculations. After they finish, filter sites by energy above the minimum.

```bash
ase db database/Ni111_Ni111.json step=pes -c calc_id,shift_x,shift_y,status
ase db database/Ni111_Ni111.json 'step=pes,delta_e<0.5' -c calc_id,energy,delta_e,distance
```

`energy` is in eV per cell, `delta_e` in J/m² and distances in Å. Compare only current calculations of the same model. The perpendicular scan has its own minimum for each site.

```python
from ase.db import connect

db = connect("database/Ni111_Ni111.json")
row = db.get(calc_id="match/interface")
print(row.formula, row.natoms)
```

See the [ASE database reference](https://docs.ase-lib.org/ase/db/db.html) for query syntax.

## Missing results

The orchestrator refreshes the database after a pass and after submissions. Check its log for export warnings. To rebuild the snapshot from the original run when the orchestrator has stopped, run `xinterface database -r /path/to/Ni_Ni`. This takes the run lock. A downloaded database alone cannot resume a run.

The viewer hides superseded results and explains why. For example, replacing a PES calculation can invalidate both adhesion and shear results. Editing `config.yaml` alone does not remove existing results. Check [provenance](store.md) before interpreting them.

!!! warning "Before sharing"
    The JSON can contain login names, paths, job IDs, scripts and configuration text. Inspect a copy before distributing it. The viewer binds to the local machine.
