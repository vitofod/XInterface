# Download

## Get XInterface

The source code of XInterface is hosted on [GitHub](https://github.com/vitofod/XInterface). It can be obtained with Git:

```bash
git clone https://github.com/vitofod/XInterface.git
cd XInterface
```

Alternatively, download the [ZIP archive](https://github.com/vitofod/XInterface/archive/refs/heads/main.zip) and extract it.

If the cluster has no access to the internet, download the code on a personal computer and copy it to the cluster:

```bash
rsync -a XInterface/ <user>@<cluster>:<path>/XInterface/
```

Then proceed with the [installation](installation.md).

## Update an existing copy

```bash
cd XInterface
git pull
```

Repeat the [installation](installation.md) after an update, since the dependencies may have changed.
