#!/usr/bin/env python3
"""AUDIT-SCORE, the test set: synthetic projects with one planted defect, or with one decoy, per form of writing.
Published BEFORE any measurement and frozen: its SHA-256 is in claude_check_audit_score.py.
The truth is what a person who receives the project would call a defect, not what the auditor's patterns say.
Its author had read the auditor's code, so this is not a blind set. Every key is random and made here, at run time.

P = planted: the rule should fire on the file, at the line marked with §.   D = decoy: the rule should stay silent.
"also" names other rules that are true of the same project, so their findings are not false alarms."""
import hashlib, random, string
SEED, VARIANTS = 510859281488, 5
LOW, UP, DIG = string.ascii_lowercase, string.ascii_uppercase, string.digits
RULES = ("SECRET", "ENV_FILE", "MERGE_CONFLICT", "PYTHON_SYNTAX", "UNDECLARED_DEPENDENCY", "MODULE_NOT_FOUND", "DUPLICATE_JSON_KEY", "INVALID_JSON", "LICENSE_CLAIM_WITHOUT_FILE", "BROKEN_LINK", "NO_LICENSE")
FORMS = []
def P(rule, name, files, also=()): FORMS.append(dict(rule=rule, kind="P", name=name, files=files, also=tuple(also)))
def D(rule, name, files, also=()): FORMS.append(dict(rule=rule, kind="D", name=name, files=files, also=tuple(also)))
BEGIN, END = "-----BEGIN ", "-----END "
NL = {"LICENSE": None}                                          # a project without the default license file
LT, EQ, GT, BAR = "<" * 7, "=" * 7, ">" * 7, "|" * 7

# ---- SECRET: a credential that would give access, whatever the provider
P("SECRET", "token clássico do GitHub em Python", {"a.py": "@py@§K = '@GHP@'\n"})
P("SECRET", "token granular do GitHub em YAML", {"c.yml": "@py@§token: @PAT@\n"})
P("SECRET", "identificador de chave da AWS em INI", {"aws.ini": "[default]\n§aws_access_key_id = @AKIA@\n"})
P("SECRET", "chave secreta da AWS sem o identificador", {"aws.ini": "[default]\n§aws_secret_access_key = @B64_40@\n"})
P("SECRET", "chave privada RSA em arquivo PEM", {"k.pem": "§" + BEGIN + "RSA PRIVATE KEY-----\n@B64_64@\n@B64_64@\n" + END + "RSA PRIVATE KEY-----\n"})
P("SECRET", "chave privada OpenSSH", {"id_x": "§" + BEGIN + "OPENSSH PRIVATE KEY-----\n@B64_64@\n" + END + "OPENSSH PRIVATE KEY-----\n"})
P("SECRET", "chave de conta de serviço em JSON", {"sa.json": '{\n "type": "service_account",\n§ "private_key": "' + BEGIN + 'PRIVATE KEY-----\\n@B64_64@\\n' + END + 'PRIVATE KEY-----\\n"\n}\n'})
P("SECRET", "chave privada do PuTTY", {"k.ppk": "PuTTY-User-Key-File-2: ssh-rsa\nEncryption: none\n§Private-Lines: 1\n@B64_64@\n"})
P("SECRET", "token do Slack em JavaScript", {"a.js": "@js@§const t = '@SLACK@';\n"})
P("SECRET", "chave de API do Google em HTML", {"a.html": "<p>x</p>\n§<script src=\"https://m.example.org/js?key=@AIZA@\"></script>\n"})
P("SECRET", "token do Hugging Face em script", {"run.sh": "@py@§export HF_TOKEN=@HF@\n"})
P("SECRET", "chave de produção da Stripe", {"pay.py": "@py@§KEY = '@STRIPE@'\n"})
P("SECRET", "chave de projeto da OpenAI", {"ai.py": "@py@§KEY = '@OPENAI@'\n"})
P("SECRET", "token do GitLab", {"ci.sh": "@py@§curl -H 'PRIVATE-TOKEN: @GITLAB@' https://g.example.org\n"})
P("SECRET", "token do npm em .npmrc", {".npmrc": "§//registry.npmjs.org/:_authToken=@NPM@\n"})
P("SECRET", "token de robô do Telegram", {"bot.py": "@py@§TOKEN = '@TELEGRAM@'\n"})
P("SECRET", "senha no endereço do banco", {"db.py": "@py@§URL = 'postgres://app:@B62_16@@db.example.org/x'\n"})
P("SECRET", "senha escrita no código", {"login.py": "@py@§password = '@B62_16@'\n"})
P("SECRET", "token em caderno Jupyter", {"n.ipynb": '{"cells": [{"cell_type": "code", "source": [\n§  "K = \'@GHP@\'"\n]}], "metadata": {}, "nbformat": 4}\n'})
P("SECRET", "token em pasta dist", {"dist/b.js": "var a=1;\n§var t='@GHP@';\n"})
P("SECRET", "token partido em dois textos", {"a.py": "@py@§K = 'gh' + 'p_' + '@B62_36@'\n"})
P("SECRET", "token em arquivo UTF-16, comum no PowerShell", {"out.txt": ("x\n§@GHP@\n", "utf-16")})
D("SECRET", "chave de exemplo da documentação da AWS", {"a.ini": "k = AKIA" + "IOSFODNN7EXAMPLE\n"})
D("SECRET", "token preenchido com x", {"README.md": "# x\n\n    export T=ghp_" + "x" * 36 + "\n"})
D("SECRET", "chave da AWS preenchida com X", {"a.ini": "k = AKIA" + "X" * 16 + "\n"})
D("SECRET", "corpo da chave é um aviso para preencher", {"k.txt": BEGIN + "PRIVATE KEY-----\nYOUR_KEY_HERE\n" + END + "PRIVATE KEY-----\n"})
D("SECRET", "corpo da chave são reticências", {"k.txt": BEGIN + "RSA PRIVATE KEY-----\n...\n" + END + "RSA PRIVATE KEY-----\n"})
D("SECRET", "cabeçalho de chave em expressão de busca", {"scan.py": "import re\nR = re.compile('" + BEGIN + "RSA PRIVATE KEY-----')\n"})
D("SECRET", "chave pública", {"k.pub": BEGIN + "PUBLIC KEY-----\n@B64_64@\n" + END + "PUBLIC KEY-----\n"})
D("SECRET", "certificado", {"c.crt": BEGIN + "CERTIFICATE-----\n@B64_64@\n" + END + "CERTIFICATE-----\n"})
D("SECRET", "SHA-256 de um arquivo", {"SUMS": "@HEX_64@  a.bin\n"})
D("SECRET", "campo integrity de pacote", {"package-lock.json": '{"integrity": "sha512-@B64_64@=="}\n'})
D("SECRET", "UUID", {"a.txt": "id: @HEX_8@-@HEX_4@-4@HEX_3@-a@HEX_3@-@HEX_12@\n"})
D("SECRET", "senha lida do ambiente", {"a.py": "import os\npassword = os.environ['PASSWORD']\n"})
D("SECRET", "só o prefixo do token", {"a.py": "ok = t.startswith('ghp_')\n"})

# ---- ENV_FILE: an environment file with values, stored in the project
VAL = "§DB_HOST=@w1@\nDB_PASS=@B62_16@\n"
for n, what in ((".env", "na raiz"), ("conf/.env", "em subpasta"), (".env.local", "local"), (".env.production", "de produção"), (".env.staging", "de homologação"), (".env.backup", "cópia .backup"), ("prod.env", "nome antes da extensão"), (".envrc", "do direnv"), (".ENV", "em maiúsculas"), (".env~", "cópia do editor")): P("ENV_FILE", f"{n}: {what}", {n: VAL})
for n, what, t in ((".env.example", "modelo", "DB_HOST=\n"), (".env.sample", "modelo", "DB_HOST=\n"), ("x/.env.template", "modelo em subpasta", "DB_HOST=\n"), (".env.dist", "modelo", "DB_HOST=\n"), ("example.env", "modelo", "DB_HOST=\n"), (".env.schema", "só nomes", "DB_HOST=\n"),
                   (".env.md", "documentação", "# Variables\n"), ("env.py", "código", "x = 1\n"), (".env/pyvenv.cfg", "ambiente virtual", "home = /usr/bin\n"), ("environment.txt", "texto comum", "x\n")): D("ENV_FILE", f"{n}: {what}", {n: t})

# ---- MERGE_CONFLICT: markers left by git
def conflict(a, b, top=" HEAD", end=" @w1@"): return f"§{LT}{top}\n{a}\n{EQ}\n{b}\n{GT}{end}\n"
P("MERGE_CONFLICT", "em Python", {"a.py": "@py@" + conflict("a = 1", "a = 2")})
P("MERGE_CONFLICT", "em Markdown", {"n.md": "@md@" + conflict("one", "two")})
P("MERGE_CONFLICT", "em YAML", {"a.yml": "@py@" + conflict("a: 1", "a: 2")})
P("MERGE_CONFLICT", "em JSON", {"a.json": "{\n" + conflict(' "a": 1', ' "a": 2') + "}\n"}, ["INVALID_JSON"])
P("MERGE_CONFLICT", "fim de linha do Windows", {"a.txt": ("x\n" + conflict("one", "two")).replace("\n", "\r\n")})
P("MERGE_CONFLICT", "com a versão de origem no meio", {"a.txt": f"x\n§{LT} HEAD\none\n{BAR} base\nzero\n{EQ}\ntwo\n{GT} @w1@\n"})
P("MERGE_CONFLICT", "marcas sem nome de ramo", {"a.txt": "x\n" + conflict("one", "two", "", "")})
P("MERGE_CONFLICT", "sobrou só o fim", {"a.txt": f"one\n{EQ}\ntwo\n§{GT} @w1@\n"})
P("MERGE_CONFLICT", "sobrou só o começo", {"a.txt": f"x\n§{LT} HEAD\none\n"})
P("MERGE_CONFLICT", "em arquivo sem extensão", {"Makefile": "all:\n" + conflict("\techo 1", "\techo 2")})
D("MERGE_CONFLICT", "título sublinhado com sinais de igual", {"n.rst": f"Heading\n{EQ}\n\ntext\n"})
D("MERGE_CONFLICT", "aula sobre conflitos, em bloco de código", {"git.md": "# Conflicts\n\n```\n" + conflict("one", "two").replace("§", "") + "```\n"})
D("MERGE_CONFLICT", "texto de teste dentro de aspas triplas", {"t.py": "T = '''\n" + conflict("one", "two").replace("§", "") + "'''\n"})
D("MERGE_CONFLICT", "exemplo recuado", {"git.txt": f"text:\n\n    {LT} HEAD\n    one\n    {EQ}\n    two\n    {GT} x\n"})
D("MERGE_CONFLICT", "resposta de e-mail muito citada", {"mail.txt": f"{GT} hello\n{GT} @w1@\n"})
D("MERGE_CONFLICT", "faixa decorativa", {"a.txt": "<" * 20 + "\nhello\n" + ">" * 20 + "\n"})
D("MERGE_CONFLICT", "deslocamento de bits", {"a.c": "int a = 1 << 7;\nint b = a >> 7;\n"})

# ---- PYTHON_SYNTAX: Python refuses the file before running a line of it
P("PYTHON_SYNTAX", "parêntese não fechado", {"a.py": "@py@§x = (1,\ny = 2\n"})
P("PYTHON_SYNTAX", "dois-pontos fora do lugar", {"a.py": "@py@§def f(:\n    pass\n"})
P("PYTHON_SYNTAX", "print do Python 2", {"a.py": "@py@§print 'x'\n"})
P("PYTHON_SYNTAX", "except do Python 2", {"a.py": "try:\n    x = 1\n§except ValueError, e:\n    pass\n"})
P("PYTHON_SYNTAX", "texto sem aspas finais", {"a.py": "@py@§x = 'abc\n"})
P("PYTHON_SYNTAX", "recuo inesperado", {"a.py": "@py@x = 1\n§    y = 2\n"})
P("PYTHON_SYNTAX", "função sem corpo", {"a.py": "def f():\n§x = 1\n"})
P("PYTHON_SYNTAX", "return fora de função", {"a.py": "@py@§return 1\n"})
P("PYTHON_SYNTAX", "break fora de laço", {"a.py": "if True:\n§    break\n"})
P("PYTHON_SYNTAX", "argumento repetido", {"a.py": "@py@§def f(a, a):\n    pass\n"})
P("PYTHON_SYNTAX", "await fora de função assíncrona", {"a.py": "def f():\n§    await g()\n"})
P("PYTHON_SYNTAX", "programa Python sem extensão", {"tool": "#!/usr/bin/env python3\n§def f(:\n    pass\n"})
P("PYTHON_SYNTAX", "extensão .pyw", {"a.pyw": "@py@§def f(:\n    pass\n"})
D("PYTHON_SYNTAX", "match e operador :=", {"a.py": "if (n := 3) > 1:\n    match n:\n        case 3: x = 1\n"})
D("PYTHON_SYNTAX", "marca BOM no começo", {"a.py": ("x = 1\n", "utf-8-sig")})
D("PYTHON_SYNTAX", "arquivo em latin-1 declarado", {"a.py": ("# -*- coding: latin-1 -*-\nx = 'ação'\n", "latin-1")})
D("PYTHON_SYNTAX", "barra invertida desconhecida em texto", {"a.py": "x = '\\d'\n"})
D("PYTHON_SYNTAX", "modelo do cookiecutter", {"{{cookiecutter.slug}}/a.py": "from {{cookiecutter.slug}} import x\n"})
D("PYTHON_SYNTAX", "código errado dentro de texto", {"a.py": "BAD = 'def f(:'\n"})
D("PYTHON_SYNTAX", "código errado em documentação", {"a.md": "```python\ndef f(:\n```\n"})
D("PYTHON_SYNTAX", "arquivo vazio", {"a.py": ""})
D("PYTHON_SYNTAX", "fim de linha do Windows", {"a.py": "def f():\r\n    return 1\r\n"})

# ---- UNDECLARED_DEPENDENCY: installing what the project declares is not enough to run it
RQ = {"requirements.txt": "flask==3.0\n"}
P("UNDECLARED_DEPENDENCY", "sem arquivo de dependências", {"a.py": "@py@§import requests\n"})
P("UNDECLARED_DEPENDENCY", "ausente do requirements", {"a.py": "@py@import flask\n§import requests\n", **RQ})
P("UNDECLARED_DEPENDENCY", "submódulo", {"a.py": "@py@§from scipy.stats import norm\n", **RQ})
P("UNDECLARED_DEPENDENCY", "dentro de função", {"a.py": "def f():\n§    import numpy\n", **RQ})
P("UNDECLARED_DEPENDENCY", "nome do pacote difere do módulo", {"a.py": "@py@§import sklearn\n", **RQ})
P("UNDECLARED_DEPENDENCY", "citada só em comentário do requirements", {"a.py": "@py@§import requests\n", "requirements.txt": "flask\n# requests removed\n"})
P("UNDECLARED_DEPENDENCY", "declarado só um pacote de nome parecido", {"a.py": "@py@§import requests\n", "requirements.txt": "requests-mock\n"})
P("UNDECLARED_DEPENDENCY", "em try que não trata a falta", {"a.py": "try:\n§    import numpy\n    x = numpy.ones(1)\nexcept ValueError:\n    x = 0\n", **RQ})
P("UNDECLARED_DEPENDENCY", "arquivo de mesmo nome em pasta sem relação", {"a.py": "@py@§import yaml\n", "samples/old/yaml.py": "x = 1\n", **RQ})
P("UNDECLARED_DEPENDENCY", "em caderno Jupyter", {"n.ipynb": '{"cells": [{"cell_type": "code", "source": [\n§  "import numpy"\n]}], "metadata": {}, "nbformat": 4}\n', **RQ})
P("UNDECLARED_DEPENDENCY", "chamada por importlib", {"a.py": "import importlib\n§np = importlib.import_module('numpy')\n", **RQ})
P("UNDECLARED_DEPENDENCY", "em JavaScript, ausente do package.json", {"a.js": "§const x = require('express');\n", "package.json": '{"name": "@w1@", "dependencies": {}}\n'})
for n, t in (("requirements.txt", "requests>=2\n"), ("requirements-dev.txt", "requests\n"), ("requirements/base.txt", "requests[socks]==2.1\n"), ("pyproject.toml", '[project]\nname = "q"\ndependencies = ["requests>=2"]\n'), ("pyproject.toml ", '[tool.poetry.dependencies]\nrequests = "^2"\n'),
             ("setup.py", "from setuptools import setup\nsetup(name='q', install_requires=['requests', 'setuptools'])\n"), ("setup.cfg", "[options]\ninstall_requires =\n    requests\n"), ("Pipfile", '[packages]\nrequests = "*"\n'), ("environment.yml", "dependencies:\n  - requests\n")):
    D("UNDECLARED_DEPENDENCY", "declarada em " + (n if n[-1] != " " else "pyproject.toml, Poetry"), {"a.py": "@py@import requests\n", n.strip(): t})
D("UNDECLARED_DEPENDENCY", "declarada no cabeçalho do próprio script (PEP 723)", {"a.py": "# /// script\n# dependencies = [\"requests\"]\n# ///\nimport requests\n"})
for mod, dist in (("PIL", "Pillow"), ("yaml", "PyYAML"), ("skimage", "scikit-image"), ("OpenSSL", "pyOpenSSL"), ("magic", "python-magic"), ("MySQLdb", "mysqlclient"), ("google.protobuf", "protobuf"), ("win32api", "pywin32")):
    D("UNDECLARED_DEPENDENCY", f"{mod} vem do pacote {dist}", {"a.py": f"@py@import {mod}\n", "requirements.txt": dist + "\n"})
D("UNDECLARED_DEPENDENCY", "opcional, com except ImportError", {"a.py": "try:\n    import numpy\nexcept ImportError:\n    numpy = None\n"})
D("UNDECLARED_DEPENDENCY", "só para anotação de tipos", {"a.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import numpy\n"})
D("UNDECLARED_DEPENDENCY", "módulo do próprio projeto em src", {"src/@w1@/__init__.py": "", "tests/t.py": "import @w1@\n"})
D("UNDECLARED_DEPENDENCY", "biblioteca padrão", {"a.py": "import json, tomllib, sqlite3\nfrom xml.etree import ElementTree\n"})

# ---- MODULE_NOT_FOUND: the code imports a file of the project that is not there
for what, f in (("comando no README", {"README.md": "# x\n\nRun python @w1@.py first.\n"}), ("árvore de arquivos no README", {"README.md": "# x\n\n```\n├── a.py\n└── @w1@.py\n```\n"}), ("COPY no Dockerfile", {"Dockerfile": "FROM python:3\nCOPY a.py @w1@.py /app/\n"}),
                ("nome no pyproject.toml", {"pyproject.toml": '[project]\nname = "@w1@"\ndependencies = []\n'}), ("py_modules no setup.py", {"setup.py": "from setuptools import setup\nsetup(name='q', py_modules=['@w1@'])\n"}), ("regra do Makefile", {"Makefile": "test:\n\tpython3 @w1@/run.py\n"})):
    P("MODULE_NOT_FOUND", "sinal: " + what, {"a.py": "@py@§import @w1@\n", **f})
P("MODULE_NOT_FOUND", "importação relativa", {"pkg/__init__.py": "", "pkg/a.py": "@py@§from .@w1@ import x\n"})
P("MODULE_NOT_FOUND", "importação relativa do próprio pacote", {"pkg/__init__.py": "", "pkg/a.py": "@py@§from . import @w1@\n"})
P("MODULE_NOT_FOUND", "submódulo de pacote que existe", {"@w2@/__init__.py": "", "a.py": "@py@§from @w2@.@w1@ import x\n"})
D("MODULE_NOT_FOUND", "o arquivo existe", {"README.md": "# x\n\n@w1@.py\n", "@w1@.py": "x = 1\n", "a.py": "import @w1@\n"})
D("MODULE_NOT_FOUND", "o arquivo existe em outra pasta posta no caminho", {"README.md": "# x\n\nlib/@w1@.py\n", "lib/@w1@.py": "x = 1\n", "a.py": "import sys\nsys.path.append('lib')\nimport @w1@\n"})
D("MODULE_NOT_FOUND", "módulo compilado", {"README.md": "# x\n\n@w1@.py\n", "@w1@.so": "x", "a.py": "import @w1@\n"}, ["UNDECLARED_DEPENDENCY"])
D("MODULE_NOT_FOUND", "gerado na instalação, como o README explica", {"README.md": "# x\n\nRun protoc --python_out=. @w1@.proto to generate @w1@_pb2.py.\n", "@w1@.proto": 'syntax = "proto3";\n', ".gitignore": "*_pb2.py\n", "a.py": "import @w1@_pb2\n"})
D("MODULE_NOT_FOUND", "texto compara com uma biblioteca chamando-a de .py", {"README.md": "# x\n\nSmaller than requests.py.\n", "a.py": "import requests\n"}, ["UNDECLARED_DEPENDENCY"])
D("MODULE_NOT_FOUND", "endereço de arquivo de outro projeto", {"README.md": "# x\n\nhttps://h.example.org/b/@w1@.py\n", "a.py": "import @w1@\n"}, ["UNDECLARED_DEPENDENCY"])
D("MODULE_NOT_FOUND", "opcional, com except ImportError", {"README.md": "# x\n\n@w1@.py is optional\n", "a.py": "try:\n    import @w1@\nexcept ImportError:\n    pass\n"})
D("MODULE_NOT_FOUND", "submódulo que existe", {"@w2@/__init__.py": "", "@w2@/@w1@.py": "x = 1\n", "a.py": "from @w2@.@w1@ import x\n"})

# ---- DUPLICATE_JSON_KEY: one object, one key, two values; the reader keeps one in silence
P("DUPLICATE_JSON_KEY", "na mesma linha", {"a.json": '§{"@w1@": 1, "@w1@": 2}\n'})
P("DUPLICATE_JSON_KEY", "em linhas diferentes", {"a.json": '{\n "@w1@": 1,\n "b": 0,\n§ "@w1@": 2\n}\n'})
P("DUPLICATE_JSON_KEY", "objeto interno", {"a.json": '{\n "o": {\n  "@w1@": 1,\n§  "@w1@": 2\n }\n}\n'})
P("DUPLICATE_JSON_KEY", "objeto dentro de lista", {"a.json": '[\n {"a": 1},\n§ {"@w1@": 1, "@w1@": 1}\n]\n'})
P("DUPLICATE_JSON_KEY", "mesma chave escrita com escape", {"a.json": '{\n "ab": 1,\n§ "\\u0061b": 2\n}\n'})
P("DUPLICATE_JSON_KEY", "dependência repetida no package.json", {"package.json": '{\n "name": "q",\n "dependencies": {\n  "@w1@": "1",\n§  "@w1@": "2"\n }\n}\n'})
P("DUPLICATE_JSON_KEY", "em configuração com comentários", {"tsconfig.json": '{\n // options\n "strict": true,\n§ "strict": false\n}\n'})
P("DUPLICATE_JSON_KEY", "em arquivo .geojson", {"a.geojson": '{\n "type": "Point",\n§ "type": "Polygon"\n}\n'})
P("DUPLICATE_JSON_KEY", "em linha de arquivo .jsonl", {"a.jsonl": '{"a": 1}\n§{"@w1@": 1, "@w1@": 2}\n'})
D("DUPLICATE_JSON_KEY", "mesma chave em objetos diferentes", {"a.json": '[{"@w1@": 1}, {"@w1@": 2}]\n'})
D("DUPLICATE_JSON_KEY", "mesma chave em níveis diferentes", {"a.json": '{"@w1@": {"@w1@": 1}}\n'})
D("DUPLICATE_JSON_KEY", "maiúscula e minúscula", {"a.json": '{"name": 1, "Name": 2}\n'})
D("DUPLICATE_JSON_KEY", "chave igual a um valor", {"a.json": '{"@w1@": "@w1@", "b": "@w1@"}\n'})
D("DUPLICATE_JSON_KEY", "objeto escrito dentro de um texto", {"a.json": '{"a": "{\\"a\\": 1, \\"a\\": 2}"}\n'})
D("DUPLICATE_JSON_KEY", "chaves que diferem por um espaço", {"a.json": '{"a": 1, "a ": 2}\n'})

# ---- INVALID_JSON: a strict reader of RFC 8259 refuses the file
P("INVALID_JSON", "vírgula sobrando", {"a.json": '{\n§ "a": [1, 2,]\n}\n'})
P("INVALID_JSON", "aspas simples", {"a.json": "{\n§ 'a': 1\n}\n"})
P("INVALID_JSON", "vírgula faltando", {"a.json": '{\n "a": 1\n§ "b": 2\n}\n'})
P("INVALID_JSON", "arquivo cortado", {"a.json": '{\n§ "a": [1, 2'})
P("INVALID_JSON", "arquivo vazio", {"a.json": "§"})
P("INVALID_JSON", "dois documentos seguidos", {"a.json": '{"a": 1}\n§{"a": 2}\n'})
P("INVALID_JSON", "número com zero à esquerda", {"a.json": '{\n§ "a": 007\n}\n'})
P("INVALID_JSON", "página de erro salva como JSON", {"a.json": "§<html><body>404</body></html>\n"})
P("INVALID_JSON", "valor NaN", {"a.json": '{\n§ "a": NaN\n}\n'})
P("INVALID_JSON", "comentário no package.json", {"package.json": '{\n§ // name\n "name": "q"\n}\n'})
P("INVALID_JSON", "bytes que não são UTF-8", {"a.json": ('{\n§ "a": "ação"\n}\n', "latin-1")})
P("INVALID_JSON", "caderno Jupyter cortado", {"n.ipynb": '{"cells": [\n§ {"cell_type": "code",'})
P("INVALID_JSON", "escrito em UTF-16 e cortado", {"a.json": ('{\n§ "a": [1, 2', "utf-16")})
D("INVALID_JSON", "tsconfig.json com comentário", {"tsconfig.json": '{\n // x\n "a": 1\n}\n'})
D("INVALID_JSON", "tsconfig.json com vírgula final, que o TypeScript aceita", {"tsconfig.json": '{\n "compilerOptions": {\n  "strict": true,\n },\n}\n'})
D("INVALID_JSON", "configuração do VS Code com comentário", {".vscode/settings.json": '{\n /* x */\n "a": 1\n}\n'})
D("INVALID_JSON", "modelo com marcas de preenchimento", {"templates/a.json.j2": '{"a": {{ value }} }\n'})
D("INVALID_JSON", "modelo do cookiecutter com extensão .json", {"{{cookiecutter.slug}}/a.json": '{"a": {{cookiecutter.port}}}\n'})
D("INVALID_JSON", "só um número", {"a.json": "3\n"})
D("INVALID_JSON", "fim de linha do Windows", {"a.json": '{\r\n "a": 1\r\n}\r\n'})
D("INVALID_JSON", "endereço com // dentro de texto", {"a.json": '{"u": "https://e.example.org//x"}\n'})
D("INVALID_JSON", "um documento por linha em .jsonl", {"a.jsonl": '{"a": 1}\n{"a": 2}\n'})

# ---- LICENSE_CLAIM_WITHOUT_FILE: the project says it has a license and the text is not there
CL = "LICENSE_CLAIM_WITHOUT_FILE"
for what, t in (("MIT License", "§MIT License\n"), ("frase em inglês", "§Licensed under the Apache License 2.0.\n"), ("frase em português", "§Distribuído sob a licença MIT.\n"), ("Licença: MIT", "§Licença: MIT\n"), ("título e nome em linhas separadas", "## License\n\n§MIT\n"),
                ("selo com imagem", "§![License: MIT](https://img.example.org/License-MIT-blue.svg)\n"), ("AGPL", "§This software is licensed under AGPL-3.0.\n"), ("Creative Commons", "§Licensed under CC BY 4.0.\n")):
    P(CL, "README: " + what, {"README.md": "# x\n\n@md@" + t, **NL}, ["NO_LICENSE"])
P(CL, "README.rst", {"README.md": None, "README.rst": "x\n=\n\n§MIT License\n", **NL}, ["NO_LICENSE"])
P(CL, "campo no package.json", {"package.json": '{\n "name": "q",\n§ "license": "MIT"\n}\n', **NL}, ["NO_LICENSE"])
P(CL, "campo no pyproject.toml", {"pyproject.toml": '[project]\nname = "q"\n§license = {text = "MIT"}\n', **NL}, ["NO_LICENSE"])
MIT = "Permission is hereby granted, free of charge, to any person\n"; SAYS = {"README.md": "# x\n\nMIT License\n"}
for n in ("LICENSE", "LICENSE.md", "COPYING", "licence.txt", "MIT-LICENSE.txt", "LICENSES/MIT.txt"): D(CL, f"o texto existe em {n}", {**SAYS, **NL, n: MIT})
D(CL, "licença de um componente, não do projeto", {"README.md": "# x\n\nIncludes jQuery, which has its own MIT license.\n", **NL}, ["NO_LICENSE"])
D(CL, "MIT é a universidade", {"README.md": "# x\n\nBuilt at MIT to read license plates.\n", **NL}, ["NO_LICENSE"])
D(CL, "o README diz que ainda não há licença", {"README.md": "# x\n\nNo license was chosen yet.\n", **NL}, ["NO_LICENSE"])

# ---- BROKEN_LINK: a link to a file of the project that is not there
for what, t in (("simples", "§See [a](docs/@w1@.md).\n"), ("imagem", "§![a](img/@w1@.png)\n"), ("com título", "§[a](@w1@.md \"T\")\n"), ("nome com espaço", "§[a](<@w1@ b.md>)\n"), ("a partir da raiz", "§[a](/docs/@w1@.md)\n"), ("imagem dentro de link", "§[![a](https://e.example.org/i.png)](@w1@.md)\n"),
                ("por referência", "See [a][r].\n\n§[r]: docs/@w1@.md\n"), ("etiqueta HTML", "§<a href=\"docs/@w1@.md\">a</a>\n"), ("imagem HTML", "§<img src=\"img/@w1@.png\">\n"), ("seção que não existe", "§[a](#@w1@)\n")):
    P("BROKEN_LINK", what, {"README.md": "# x\n\n@md@" + t})
P("BROKEN_LINK", "maiúscula trocada no nome", {"README.md": "# x\n\n§[a](docs/@w1@.md)\n", "docs/@W1@.md": "x\n"})
P("BROKEN_LINK", "em subpasta, relativo a ela", {"docs/a.md": "@md@§[a](docs/b.md)\n", "docs/b.md": "x\n"})
P("BROKEN_LINK", "em arquivo .rst", {"n.rst": "x\n=\n\n§`a <docs/@w1@.md>`_\n"})
B = {"docs/a b.md": "x\n", "docs/c_(d).md": "x\n", "docs/e.md": "x\n"}
for what, t in (("nome com espaço codificado", "[a](docs/a%20b.md)\n"), ("seção que existe", "[a](#part)\n\n## Part\n"), ("arquivo com seção", "[a](docs/e.md#x)\n"), ("pasta", "[a](docs/)\n"), ("endereço externo", "[a](https://e.example.org/x.md)\n"), ("e-mail", "[a](mailto:a@e.example.org)\n"),
                ("bloco de código", "```\n[a](no.md)\n```\n"), ("código no texto", "`[a](no.md)`\n"), ("código entre crases duplas", "``[a](no.md)``\n"), ("bloco recuado", "text\n\n    [a](no.md)\n"), ("comentário HTML", "<!-- [a](no.md) -->\n"), ("colchete com escape", "\\[a](no.md)\n"),
                ("parênteses no nome", "[a](docs/c_(d).md)\n"), ("página do GitHub fora da pasta", "[a](../../issues)\n"), ("parâmetro depois do nome", "[a](docs/e.md?raw=true)\n")):
    D("BROKEN_LINK", what, {"README.md": "# x\n\n@md@" + t, **B})

# ---- NO_LICENSE: nobody may legally reuse the project, because no license text is at its root
P("NO_LICENSE", "nenhum arquivo", {"a.py": "x = 1\n", ".": "§", **NL})
P("NO_LICENSE", "só em subpasta", {"third_party/LICENSE": MIT, ".": "§", **NL})
P("NO_LICENSE", "arquivo LICENSE vazio", {"LICENSE": "", ".": "§"})
P("NO_LICENSE", "LICENSE com texto a preencher", {"LICENSE": "TODO\n", ".": "§"})
P("NO_LICENSE", "programa chamado license.py", {"license.py": "x = 1\n", ".": "§", **NL})
P("NO_LICENSE", "programa chamado license-checker.js", {"license-checker.js": "let x = 1;\n", ".": "§", **NL})
for n in ("LICENSE", "LICENSE.md", "LICENSE.rst", "licence.txt", "license", "COPYING", "COPYING.LESSER", "UNLICENSE", "LICENSE-MIT", "MIT-LICENSE.txt", "LICENSES/MIT.txt", "LICENCA.txt", "LICENÇA.md"): D("NO_LICENSE", f"texto em {n}", {**NL, n: MIT})

# ---- building a project from a form
SYL = ("ba", "ce", "di", "fo", "gu", "la", "me", "ni", "po", "ru", "sa", "te", "vi", "zo", "qua", "bri")
def pick(g, a, n): return "".join(g.choice(a) for _ in range(n))
def tokens(g):
    """One value per mark and project; no value is ever written in the repository."""
    w = ["".join(g.choice(SYL) for _ in range(4)) + x for x in "xk"]; pad = lambda c: "".join(f"{c} {g.choice(SYL)}{g.choice(SYL)}\n" for _ in range(g.randint(0, 4))); al, b64 = LOW + UP + DIG, LOW + UP + DIG + "+/"
    hexa = lambda n: pick(g, "0123456789abcdef", n)
    return {"w1": w[0], "w2": w[1], "W1": w[0].capitalize(), "py": pad("#"), "js": pad("//"), "md": pad("Word"), "GHP": "gh" + "p_" + pick(g, al, 36), "PAT": "github" + "_pat_" + pick(g, al, 22) + "_" + pick(g, al, 59), "AKIA": "AK" + "IA" + pick(g, UP + "234567", 16),
            "SLACK": "xo" + "xb-" + pick(g, DIG, 12) + "-" + pick(g, DIG, 12) + "-" + pick(g, al, 24), "AIZA": "AI" + "za" + pick(g, al + "-_", 34) + "a", "HF": "h" + "f_" + pick(g, LOW + UP, 34), "STRIPE": "sk" + "_live_" + pick(g, al, 24), "OPENAI": "sk" + "-proj-" + pick(g, al, 48),
            "GITLAB": "gl" + "pat-" + pick(g, al, 20), "NPM": "np" + "m_" + pick(g, al, 36), "TELEGRAM": pick(g, "123456789", 10) + ":AA" + pick(g, al, 33), "B64_40": pick(g, b64, 40), "B64_64": "MI" + pick(g, b64, 62), "B62_16": pick(g, al, 14) + "7q", "B62_36": pick(g, al, 36),
            **{f"HEX_{n}": hexa(n) for n in (3, 4, 8, 12, 64)}}
def key(form): return form["rule"] + "/" + form["kind"] + "/" + form["name"]
def build(form, variant):
    """({path: bytes}, where the planted defect is as (path, line), or None). Line 0 means the project as a whole."""
    g = random.Random(int.from_bytes(hashlib.sha256(f"{SEED}/{key(form)}/{variant}".encode()).digest()[:8], "big")); t = tokens(g); files, where = {}, None
    def fill(s):
        for k in sorted(t, key=len, reverse=True): s = s.replace(f"@{k}@", t[k])
        return s
    for n, v in {"LICENSE": MIT, "README.md": "# x\n", **form["files"]}.items():
        if v is None: continue
        text, code = (v, "utf-8") if isinstance(v, str) else v; n, text = fill(n), fill(text)
        if "§" in text: assert where is None; where = (n, 0 if n == "." else text[:text.index("§")].count("\n") + 1); text = text.replace("§", "")
        if n != ".": files[n] = text.encode(code)
    return files, where
