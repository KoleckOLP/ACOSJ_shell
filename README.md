# ACOSJ_shell

Interactive Python CLI tool for transmitting APDUs and communicating with ACOSJ / Java Card applets over PC/SC smart card readers.

## Prerequisites

* **Python <= 3.13** (Required: `pyscard` binary wheels are not supported on newer Python versions).
* PC/SC Smart Card Reader (e.g., GHI NC001, Identiv SCR3310v2, or similar).

## Installation

1. clone the repo `git clone https://github.com/KoleckOLP/ACOSJ_shell.git`

2. download python 3.13 `py install 3.13` (assuming py manager on Windows)

2. create a venv of python 3.13 or older `py -3.13 -m venv .venv`

3. activate venv `.\.venv\Scripts\Activate.ps1 ` (assuming powershell)

4. update your pip `py -m pip install -U pip`

5. install dependencies `py -m pip install -Ur requirements.txt`

## Usage

1. run scrip by `py acosj_shell.py`

I recommend reading the script cause the commands that can be used are written inside.
