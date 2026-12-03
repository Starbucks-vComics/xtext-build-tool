# PlantUML presentation

## Shared aesthetics

`plantuml/common.py` defines the house style every renderer reuses, ported
from the original Eclipse generator:

| Element | Value |
|---------|-------|
| Shadows | off (`skinparam shadowing false`) |
| Font | Segoe UI / Arial, rounded corners (8) |
| Arrows | `#2C3E50`, thickness 1.5, `left to right direction` |
| No Graphviz | `!pragma layout smetana` when `--layout smetana` |
| Status fills | APPROVED `#D4EFDF` · REVIEW `#FCF3CF` · DRAFT `#D6EAF8` · REJECTED `#FADBD8` |
| Priority borders | HIGH `#E67E22` · CRITICAL `#C0392B` (3px, via stereotype skinparams) |
| Risk fill / unmitigated | `#FADBD8` + red border stereotype `<<Unmitigated Risk>>` |

## Node links back to source

```mermaid
flowchart LR
    subgraph Links["class Links"]
        N["style 'none'<br/>plain labels"]
        V["style 'vscode'<br/>[[vscode://file/abs/path:line:col label]]"]
    end
    M["get_location(obj)<br/>from textX"] --> V
    V --> S["clicking an SVG node<br/>opens the source line in VS Code"]
    style Links fill:#F4F6F7,stroke:#2C3E50
```

`Links.url()` returns `None` for models parsed from a string (nothing to jump to), which is why `--links none` is the default for `textx generate` output but `vscode` for `ramde build`.

## Build output dispatch

`ramde build` selects output renderers through each `DSLSpec`. Requirements
models default to a report PDF and a standalone SRS PDF. Both are generated
with ReportLab and contain textual requirements, risk, coverage, and
traceability information; requirements do not produce PlantUML diagrams or
require PlantUML. The optional `latex` output (`core/latex.py`) writes the
requirements as a `longtable` fragment (`<base>.tex`) for inclusion in a LaTeX
report. State machines can also select the `web` renderer for an
interactive HTML view.

## End-to-end data flow

```mermaid
flowchart LR
    R["diagram DSL models"] --> P["renderer.render(model, Links, layout)"]
    P --> H["header(layout) + skinparams"]
    P --> L["labels with optional [[vscode links]]"]
    P --> S["alias-safe identifiers via sanitize()"]
    H & L & S --> U["single .puml string"]
    U -->|diagram output| F1["<base>.puml / .svg / .png"]
    M["requirements model"] --> F2["<base>.pdf"]
    M --> F3["<base>.srs.pdf"]
    M --> F4["<base>.tex (latex)"]
```
