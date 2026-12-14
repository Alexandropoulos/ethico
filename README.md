
# THUFIR — A Virtual Ethics Advisor


THUFIR is an interactive ethics advisor that combines an LLM-powered chatbot with the [HERA machine ethics library](https://github.com/existenzquantor/ethics) to formally model and evaluate moral dilemmas.

This repository is intended for developers. THUFIR will be available to end users as a web application requiring no local installation or technical expertise.

[Setup](#setup) · [Testing](#testing) · [System Description](#system-description) · [Scope](#scope) · [Ethical Frameworks](#ethical-frameworks) · [License](#license)

## Setup

The application requires GNU/Linux or Windows with [WSL](https://learn.microsoft.com/en-us/windows/wsl/), Python 3.12 and [uv](https://docs.astral.sh/uv/).

Clone the repository:

```bash
git clone https://github.com/Alexandropoulos/ethico.git
cd ethico
```

Install system dependencies (Ubuntu/Debian) and uv:

```bash
sudo apt update
sudo apt install -y curl build-essential python3-dev unzip
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Install project dependencies:

```bash
uv sync --locked
```

HERA and its native CUDD dependency are built and installed automatically when required. The initial installation may take longer due to native compilation.

Configure the environment:

```bash
cp .env.example .env
```

Edit `.env` with the required variables listed in [`.env.example`](.env.example), including your [OpenAI API key](https://platform.openai.com/api-keys) and [Supabase](https://supabase.com/) configuration.

Run the application:

```bash
uv run reflex run
```

Open [http://localhost:3000](http://localhost:3000).

## Testing

Run the automated test suite:

```bash
uv run pytest test/ -v
```

The tests cover dilemma model validation and ethical evaluation against predefined Kantian and Utilitarian reference verdicts. No external API credentials are required.

## System Description

THUFIR combines two components:

- **LLM-powered chatbot:** Elicits and structures information about moral dilemmas through natural-language interaction.
- **Deterministic ethics engine:** Formally models and evaluates dilemmas using HERA.

The system aims to support moral reasoning, provide transparent ethical evaluations and enable users to explore different ethical theories.

For the underlying formalism, see the [original HERA repository](https://github.com/existenzquantor/ethics) and the paper [The HERA Approach to Morally Competent Robots](https://doi.org/10.1109/IROS.2017.8206625).

## Scope

THUFIR evaluates moral dilemmas that satisfy the following conditions:

1. **Binary choice:** Performing an action or refraining from it.
2. **Known action:** The action under consideration is clearly defined.
3. **Known consequences:** The consequences of the action are known.
4. **Known causal relationships:** Causal links between the action and its consequences are established.
5. **Comparable utilities:** The utilities of consequences can be ranked relative to one another.
6. **Identifiable moral patients:** The individuals or entities affected by the action are known.
7. **Identifiable agent goals:** The agent's goals can be determined.
8. **Deterministic outcomes:** Probabilistic or uncertain outcomes are excluded.

The chatbot is responsible for identifying and enforcing these constraints. Dilemmas that do not satisfy them fall outside the system's scope.

## Ethical Frameworks

THUFIR implements two ethical principles:

- **[Act Utilitarianism](https://en.wikipedia.org/wiki/Act_utilitarianism):** Evaluates actions according to their consequences for overall utility.
- **[Kantian Humanity Principle](https://plato.stanford.edu/entries/kant-moral/):** Evaluates whether persons are treated as ends in themselves rather than merely as means.

These principles represent distinct ethical approaches and may yield divergent evaluations of the same dilemma.

## License

THUFIR (Ethico) is free and open-source software licensed under the [GNU Affero General Public License v3.0 or later](LICENSE) (AGPL-3.0-or-later).

Third-party components retain their respective licenses:

| Component | License |
| --- | --- |
| [HERA](https://github.com/existenzquantor/ethics) | MIT |
| [CUDD](https://github.com/ivmai/cudd) | BSD 3-Clause |

See [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for third-party copyright and license notices.
