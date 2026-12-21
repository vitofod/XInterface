# Local database for structure visualization

Each run collects its results in a single file, `database/<system>.json`, which contains the structures, the energies, the parameters of the calculations and the results of the analyses. The file can be copied to a personal computer and explored in the browser. The outputs of the calculations, which are much larger, do not need to be transferred.

## Download the database

The database is updated automatically while the workflow runs. It can be copied at any time, also before the run is completed. From the personal computer:

```bash
mkdir -p Ni_Ni
rsync -a <user>@<cluster>:<path>/run/Ni_Ni/database Ni_Ni/
```

Repeat the command to obtain the most recent results.

## Open the database

XInterface must be [installed](installation.md) on the personal computer. Open the database with

```bash
xinterface view Ni_Ni
```

and visit <http://localhost:5000>. Press `Ctrl+C` in the terminal to close it.

Several runs can be opened together. In this case an additional page compares their main results:

```bash
xinterface view Ni_Ni Fe_Ni Fe_Fe
```

The pages load two visualization libraries from the internet, so a network connection is required. No data leave the computer.

## Explore the results

The examples below refer to the Ni(111)/Ni(111) interface of the [tutorial](tutorial.md).

### Results

The page **Results** summarises the properties of the interface: adhesion energy, work of separation, corrugation, shear strength, perpendicular PES and charge displacement. The figures are interactive. Selecting a point of the PES opens the corresponding calculation.

![Page Results: main properties and potential energy surface of the Ni(111)/Ni(111) interface](figures/viewer/results.png)

### Structures

The page **Structures** lists the slabs, the interface and the final structure of each calculation, with the energies and the distances between the slabs. The table can be sorted and filtered. The search field accepts conditions on the columns, for example `step=pes,delta_e<0.5`.

![Page Structures: table of the structures with their energies](figures/viewer/structures.png)

Selecting a row opens the structure in three dimensions, together with its properties and the steps of its relaxation. The structure can be rotated, repeated along the in-plane directions and downloaded in the formats XYZ, CIF and JSON. The distance between two atoms is shown by selecting them.

![Page of a structure: relaxed Ni(111)/Ni(111) interface at the site of lowest energy](figures/viewer/structure.png)

### Calculations and Files

The page **Calculations** shows the state and the parameters of each step and of its calculations. The page **Files** contains the configuration file and the text outputs of the analyses.

## Open the database on the cluster

The database can also be explored without copying it, by forwarding a port from the cluster. Connect with

```bash
ssh -L 5000:localhost:5000 <user>@<cluster>
```

then, on the cluster, run `xinterface view` in the directory of the run and visit <http://localhost:5000> on the personal computer. If the port is already in use, select another one with the option `--port` and change the `ssh` command accordingly.

## Use the database with ASE

The file is a database of the [Atomic Simulation Environment](https://ase-lib.org/ase/db/db.html) and can be read with its tools. From the command line:

```bash
ase db Ni_Ni/database/Ni111_Ni111.json step=pes -c label,energy,delta_e,distance
```

From Python:

```python
from ase.db import connect

db = connect('Ni_Ni/database/Ni111_Ni111.json')

row = db.get(calc_id='adhesion/interface_min')
atoms = row.toatoms()
print(row.energy, row.adhesion_energy, row.distance)

for row in db.select(step='pes', sort='delta_e'):
    print(row.label, row.delta_e)
```

Each structure is one row of the database. The main columns are the following.

| Column | Unit | Meaning |
|---|---|---|
| `calc_id` | | Calculation, in the form `<step>/<label>` |
| `step`, `label` | | Step of the workflow and name of the calculation |
| `status` | | State of the calculation, for example `completed` |
| `energy` | eV | Total energy |
| `delta_e` | J/m² | Energy with respect to the minimum of the step, for `pes`, `pes_scf` and `ppes` |
| `adhesion_energy` | J/m² | Adhesion energy, for the interfaces of `adhesion` |
| `distance` | Å | Distance between the two slabs |
| `shift_x`, `shift_y`, `shift_z` | Å | Displacement of the top slab |
| `total_magnetization`, `absolute_magnetization` | μ~B~ | Magnetization of the cell |

## Share the database

The database contains the configuration file and information on the jobs, such as the account, the paths and the names of the nodes. Examine its content before making it public.
