# Notes for AI coding assistants

This repository is public. Everything you write here (code, docs, screenshots, commit messages,
pull request titles, bodies and comments) is visible to everyone.

- Write in English only.
- Do not add `Claude-Session:` trailers or any links to claude.ai sessions, projects or threads
  to commit messages or files. A `Co-Authored-By:` trailer is fine. In pull request bodies, the
  owner's "Requested by" attribution line with its project link is allowed; add no other links.
- Never write machine or host names, IP addresses, portal or organization URLs, account names,
  personal paths (home folders), licence details, secrets or internal project names. Use
  placeholders such as `https://gis.example.com/portal` and `C:\GIS\...`.
- Do not add data whose licence does not allow redistribution under Apache-2.0 (code) or ODbL
  (OpenStreetMap-derived data), for example figures copied from commercial traffic services.
- Before you push, run `ruff check .`, `pytest` and `python tools/check_public.py`.
- After changing a tool or parameter, update `tools/tool_help.py` and run
  `python tools/build_help.py`.
