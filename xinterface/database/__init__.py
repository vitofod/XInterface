# Author: Vito Foderà
# Created: 2026-12-19

"""Database of a run: every structure and result of an interface in one ASE file.

A run keeps a database for each interface in a folder of its own, which can be
copied alone to another machine and opened in the browser::

    <run>/database/<system>.json

- ``build.py``: the database from the files of the run (``xinterface
  database``; the orchestrator updates it at every pass);
- ``plots.py``: the interactive figures, from the data of a database;
- ``web.py``: the pages shown by ``xinterface view``, on top of the web
  interface of ``ase.db``.

The modules are not imported here: ``web.py`` needs Flask.
"""
