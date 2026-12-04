# X-5 Global Space Data Archive backups

This branch stores independent, compressed daily snapshots of \`data/global-archive\` from the main branch.
Each archive contains a SHA-256 manifest. Verify and restore with \`scripts/backup_global_space_archive.py\`
from the main branch:

\`python scripts/backup_global_space_archive.py restore --archive SNAPSHOT.tar.gz --output ./recovered/global-archive\`

Restore writes to a new directory and refuses to overwrite an existing destination.
The workflow retains the newest 30 snapshots.
