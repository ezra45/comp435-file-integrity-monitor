Detection results on Linux (Python 3.12.3).

Cells show the result and, in parentheses, how many of the 2 files the scan hashed.

| test | type | full | fast | ctime |
|---|---|---|---|---|
| edit contents | attack | detected (2) | detected (1) | detected (1) |
| edit, same size | attack | detected (2) | detected (1) | detected (1) |
| edit, same size, restore mtime | attack | detected (2) | **MISSED** (0) | detected (1) |
| atomic save, changed content | attack | detected (2) | detected (1) | detected (1) |
| rename | attack | detected (2) | detected (1) | detected (1) |
| delete | attack | detected (1) | detected (0) | detected (0) |
| add | attack | detected (3) | detected (1) | detected (1) |
| touch | benign | ok (2) | ok (1) | ok (1) |
| editor atomic save, same content | benign | ok (2) | ok (1) | ok (1) |
| chmod | benign | ok (2) | ok (0) | ok (1) |
| hardlink (outside dir) | benign | ok (2) | ok (0) | ok (1) |
| xattr change | benign | ok (2) | ok (0) | ok (1) |
