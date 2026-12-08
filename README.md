# THUFIR - A Virtual Ethics Advisor

## Setup

The application requires GNU/Linux or Windows with WSL (Windows Subsystem for Linux). Python dependencies are managed using [uv](https://docs.astral.sh/uv/). The following instructions assume Ubuntu or another Debian-based distribution and Python 3.12.

1. **Clone the repository:**
   ```bash
   git clone https://github.com/Alexandropoulos/ethico.git
   cd ethico
   ```

2. **Install uv and essential system packages:**
   ```bash
   sudo apt update
   sudo apt install -y curl build-essential python3-dev unzip
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```
   If `uv` is not available immediately after installation, open a new terminal.

3. **Install project dependencies:**
   ```bash
   uv sync --locked
   ```
   The HERA ethics engine is included as a local package dependency. When a build is required, uv automatically downloads and compiles CUDD, builds the HERA wheel and installs it into the virtual environment. No manual installation of HERA or activation of the virtual environment is required. The initial installation may take longer because of native compilation and requires internet access.

4. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Edit `.env` to provide your OpenAI API key and Supabase configuration, along with any other required variables listed in `.env.example`.

5. **Run the application:**
   ```bash
   uv run reflex run
   ```
   The application will typically be accessible at `http://localhost:3000`.

## Testing

Run the automated ethics engine test suite from the project root:

```bash
uv run pytest test/ -v
```

The tests cover valid and invalid dilemma model validation and evaluation against predefined Kantian and Utilitarian reference verdicts. They do not require external API credentials.

## System Description

The system is designed as an interactive and transparent ethics advisor. It combines an LLM-powered chatbot, which elicits information about moral dilemmas from users, with a deterministic ethics engine that formally models and evaluates those dilemmas.

The system aims to help users understand and evaluate moral dilemmas, as well as explore the ethical theories that can be applied to moral decision-making.

### Scope

The system is limited to moral dilemmas that can be represented within HERA's formalism. The LLM-powered chatbot is responsible for identifying and enforcing these constraints during user interactions.

A dilemma must satisfy the following conditions to be modeled and evaluated:

1. **Binary choice:** The dilemma involves exactly two alternatives: performing an action or refraining from it.
2. **Known action:** The action under consideration is clearly identified.
3. **Known consequences:** The consequences of the action are known.
4. **Known causal relationships:** The causal links between the action and its consequences are established.
5. **Comparable utilities:** The utility of each consequence can be ranked relative to the others.
6. **Identifiable moral patients:** The individuals or entities affected by the action are known.
7. **Identifiable agent goals:** The agent's goals can be determined from the dilemma's description.
8. **Deterministic outcomes:** Probabilistic or uncertain outcomes are excluded; each consequence either occurs or does not.

Dilemmas that do not satisfy these conditions fall outside the system's scope and cannot be formally evaluated.

## **Ethical Frameworks**

The system implements two ethical principles:

- **Act Utilitarianism:** Evaluates actions according to their consequences for overall utility.
- **Kantian Humanity Principle:** Evaluates whether an action respects persons as ends in themselves rather than treating them merely as means.

These principles were selected because they represent distinct ethical approaches and can produce divergent evaluations of the same dilemma.

## License

The original source code of THUFIR (Ethico) is licensed under the GNU Affero General Public License, version 3 or any later version (AGPL-3.0-or-later).

The project is free and open-source software. Users are free to use, study, modify and redistribute the software in accordance with the terms of the license.

Third-party software incorporated into or used by the project remains subject to its respective licenses. In particular:

- The HERA ethics library is licensed under the MIT License.
- The CUDD library is licensed under the BSD 3-Clause License.

See [LICENSE](LICENSE) for the full project license and [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for the corresponding third-party copyright and license notices for HERA and CUDD.