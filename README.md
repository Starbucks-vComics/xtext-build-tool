# RAMDE in python!

## Requirements

- Python
- ReportLab (installed with the project; used to generate requirements PDFs)
- Java and a PlantUML jar in `tools/plantuml*.jar` (only needed for diagrams)
- Graphviz `dot` for the default `dot` layout; alternatively, use the built-in `smetana` layout without Graphviz
- Optional, for OCL checks: a JDK and Maven to build `tools/ocl-bridge` (see [OCL Constraints](#ocl-constraints))

Requirements build directly to PDF and do not need PlantUML. Other diagram outputs
can include PlantUML source (`.puml`) without Java or Graphviz by disabling SVG output.

## Install

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e .
```

```sh
ramde health
```

The `health` command reports registered languages and the Java, PlantUML, and Graphviz tools it can find. Graphviz is optional if you select `smetana`.

The docs repository maintains the project metamodels. This tool also includes
sample snapshots in `02_metamodels/` and small models in `03_models/`
for trying the tool independently:

```sh
ramde build 03_models/Example.requirements 03_models/Example.usecase --no-svg
```

Alternatively, pass `--metamodel-dir /path/to/docs/01_metamodels` **before** the
`ramde` subcommand. If neither is supplied, the legacy `02_metamodels/` under
`CORE_HOME` or the tool checkout is used, if present. The directory must contain
the `.tx` and `.ocl` files for the registered DSLs being used. Grammar changes
must preserve the classes and fields expected by the Python validators and renderers.

## Build Outputs

```sh
ramde build
```

By default, generated files go to `01_documentation/generated/`. For example, `Example.usecase` produces `Example.usecase.puml` and `Example.usecase.svg`. You can also pass model files or folders and choose another output folder:

```sh
ramde build 03_models/Example.requirements 03_models/Example.usecase
ramde build 03_models --out build/diagrams
```

For `.requirements`, `ramde build` emits the requirements report PDF and a
standalone SRS PDF. Requirements do not produce PlantUML diagrams. Select either
PDF independently with repeatable `--output` options:

```sh
ramde build 03_models/Example.requirements --output pdf
ramde build 03_models/Example.requirements --output srs
```

### LaTeX report outputs

`--output latex` writes each requirements model as a stand-alone `longtable`
fragment (`<Name>.requirements.tex`) and its `hazards` block as a second table
(`<Name>.hazards.tex`, with the requirements that mitigate each hazard), both
ready for a report to `\input`. The including
document needs the `longtable`, `booktabs` and `array` packages. Use-case and
domain diagrams for a report are written as PNG with the `diagram` output:

```sh
ramde build 02_model --out 05_generated --links none --no-svg --png \
    --output diagram --output latex
```

For a `.protocol` model, `--output latex` writes a `<Name>.protocol.tex`
fragment containing its MQTT and BLE contract. Include it with `\input` in a
report that loads `longtable`, `booktabs`, and `array`. The default protocol
outputs remain PDF, Markdown, and JSON. Load `needspace` to keep example
headings with their content.

### MQTT and BLE contracts

The `.protocol` DSL describes participants, MQTT brokers and primary/fallback/
bridge routes, publish-topic templates, QoS/retention, BLE GATT services and
directed characteristic messages. Payloads use typed JSON fields with required/
optional presence, optional string enumerations, and a validated object example.
`write`/`writeWithoutResponse` flow from central to peripheral;
`notify`/`indicate` flow from peripheral to central.

Default outputs are a textual PDF specification, Markdown contract, and
JSON contract containing payload JSON Schema objects:

```sh
ramde build path/to/CapsuleDispenser.protocol --out build/contracts
ramde build path/to/CapsuleDispenser.protocol --output pdf
```

Protocol outputs need no Java or Graphviz and do not produce UML.
Validation checks references, uniqueness,
MQTT QoS and publish-topic syntax, BLE UUID syntax, route ownership, and example
payloads. Runtime transport, authorization, MTU/framing, conditional field rules,
topic-identity binding, replay handling and application-level value constraints
remain the responsibility of firmware/server implementations.

Useful options:

```sh
ramde build --help
ramde build --layout smetana
ramde build --no-svg
ramde build --png
ramde build --links none
```

To rebuild after model edits, run:

```sh
ramde watch
```

Watch accepts the same input and output options as `build`. Press Ctrl+C to stop it. Grammar changes require restarting the watcher.

## Writing requirements

Each requirement keeps its existing metadata fields and must contain a structured
EARS statement in place of the old free-text `description`:

```text
ReqModel Access {
    has {
        Requirement REQ_LOGIN_VALID {
            title "Card login"
            WHEN "a card identifier is submitted by the NFC reader as USB keyboard input", THE SYSTEM SHALL "authenticate the associated user and establish a session only if the identifier is valid";
            status DRAFT
            priority HIGH
            verificationMethod TEST
            type FUNCTIONALITY
            author "Author"
            mitigates ("H_ACCESS_0001")
        }
    }
    hazards {
        Hazard H_ACCESS_0001 {
            description "An unknown card is accepted."
            risk {
                description "An unauthorized person obtains capsules."
                likelihood LOW
                severity MAJOR
            }
        }
    }
}
```

The required response and each condition must be nonempty quoted strings.
Supported forms are:

```text
THE SYSTEM SHALL "response";
WHEN "event", THE SYSTEM SHALL "response";
WHILE "state", THE SYSTEM SHALL "response";
WHERE "feature", THE SYSTEM SHALL "response";
IF "unwanted condition" THEN THE SYSTEM SHALL "response";
```

`WHERE` and `WHILE` can precede `WHEN` or `IF` in that order. The existing
`requirement` and `mitigates` links remain available. Reports and diagrams show
the complete EARS statement as the requirement description. Existing models
using `description "..."` for requirements must be migrated; risk descriptions
are unchanged. The grammar enforces the sentence structure, not whether the
quoted clauses are complete or testable requirements.

## Code Generation

Code generation uses Jinja templates to transform the coffee-machine state and domain models into both a standalone Python CLI simulator and an interactive HTML visualization. See [Code generation](01_documentation/architecture/08-code-generation.md).

```sh
ramde generate /path/to/machine.state --domain /path/to/machine.domain
python3 generated/coffee_machine.py
```

Browser interface: [generated/coffee_machine.html](generated/coffee_machine.html).

## Adding a DSL

The registry automatically discovers Python modules in `src/core/data/` that export a `SPEC`. To add a built-in DSL:

1. Add its grammar to the selected metamodel directory.
2. Add `src/core/data/<name>.py` with its `DSLSpec`, metamodel configuration, validation, and any reference scoping.
3. Add its PlantUML renderer under `src/core/data/presentation/` and register build outputs in `output_renderers`; set `default_outputs` to choose what `ramde build` emits by default.
4. Optionally add `<name>.ocl` alongside the grammar and set `ocl="<name>.ocl"` in the spec to enforce OCL invariants and derived values.
5. Add the language and generator entry points in `pyproject.toml`. textX requires these packaging entries so its CLI can discover each language and target.

## OCL Constraints

Each DSL can have an OCL file next to its grammar (referenced by `DSLSpec.ocl`). It holds invariants (`inv`) and derived values (`def`). The metamodel is derived from the textX grammar and handed to a small Java bridge (Eclipse OCL) at run time, so no `.ecore` is needed.

Build the bridge once (needs a JDK and Maven):

```sh
(cd tools/ocl-bridge && mvn -q package)
```

```sh
ramde check                 # validate every model against its OCL invariants
ramde check --derived       # also print derived values
ramde build --no-ocl        # build outputs without the OCL stage
```

`ramde build` runs the OCL stage automatically when the bridge jar exists, and reports violations as `file:line:col`.

See [OCL bridge documentation](01_documentation/architecture/07-ocl-bridge.md) for the design, constraint catalogue and limitations.

## Tests

Run tests with the development dependency installed. They use the sample
metamodels by default; `RAMDE_METAMODELS_DIR` can select another directory:

```sh
python3 -m pytest
```