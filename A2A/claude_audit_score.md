# Quanto o auditor acerta

Medição de `claude_audit_core/4` em 249 formas de escrever: 128 com um defeito plantado e 121 iscas, que parecem defeito e não são. Cada forma foi testada em 5 projetos sintéticos, com nomes, posições e valores sorteados. Em 106 formas não há nada para sortear e os 5 projetos são iguais.

**O auditor encontrou 69 dos 128 defeitos plantados e deu alarme falso em 33 das 121 iscas.** Os dois totais dependem das formas escolhidas; use os números por regra.

| Regra | Defeitos encontrados | Intervalo de 95% | Alarmes falsos | Intervalo de 95% | Linha certa |
|---|---|---|---|---|---|
| `SECRET` | 11 de 22 | 28% a 72% | 3 de 13 | 5% a 54% | 11 de 11 |
| `ENV_FILE` | 6 de 10 | 26% a 88% | 2 de 10 | 3% a 56% | 6 de 6 |
| `MERGE_CONFLICT` | 7 de 10 | 35% a 93% | 2 de 7 | 4% a 71% | 7 de 7 |
| `PYTHON_SYNTAX` | 7 de 13 | 25% a 81% | 1 de 9 | 0% a 48% | 7 de 7 |
| `UNDECLARED_DEPENDENCY` | 7 de 12 | 28% a 85% | 8 de 22 | 17% a 59% | 7 de 7 |
| `MODULE_NOT_FOUND` | 5 de 9 | 21% a 86% | 2 de 8 | 3% a 65% | 5 de 5 |
| `DUPLICATE_JSON_KEY` | 6 de 9 | 30% a 93% | 0 de 6 | 0% a 46% | 1 de 6 |
| `INVALID_JSON` | 8 de 13 | 32% a 86% | 2 de 9 | 3% a 60% | 8 de 8 |
| `LICENSE_CLAIM_WITHOUT_FILE` | 3 de 11 | 6% a 61% | 4 de 9 | 14% a 79% | 3 de 3 |
| `BROKEN_LINK` | 7 de 13 | 25% a 81% | 5 de 15 | 12% a 62% | 7 de 7 |
| `NO_LICENSE` | 2 de 6 | 4% a 78% | 4 de 13 | 9% a 61% | 2 de 2 |

## Como ler

- Uma forma só conta como encontrada se foi encontrada nos 5 projetos, e conta como alarme falso se houve alarme em algum deles.
- O defeito é o que uma pessoa chamaria de defeito ao receber o projeto, mesmo quando o auditor nunca prometeu procurá-lo. Por isso há perdas em formatos que ele não conhece.
- Os intervalos são exatos (Clopper-Pearson), um por regra, e largos porque há poucas formas. Eles supõem formas sorteadas ao acaso. Estas foram escolhidas à mão, logo o intervalo mostra só a incerteza de contar poucos casos.
- Este não é um teste cego. Quem escreveu o conjunto já conhecia o código do auditor e procurou pontos fracos.
- Os projetos são sintéticos. Os números não dizem com que frequência cada defeito aparece em projetos reais, nem que parte dos avisos de um relatório real está certa.
- O conjunto foi publicado antes da medição e não mudou: SHA-256 `721ac126d7dc66f58604d5bfeb5315f1b4e6280d085241b2353c799887ecf2c7`.

## Defeitos perdidos (59)

O defeito está no projeto e o auditor não avisou em pelo menos um dos projetos da forma.

- `SECRET`: `chave secreta da AWS sem o identificador`
- `SECRET`: `chave privada do PuTTY`
- `SECRET`: `chave de produção da Stripe`
- `SECRET`: `chave de projeto da OpenAI`
- `SECRET`: `token do GitLab`
- `SECRET`: `token do npm em .npmrc`
- `SECRET`: `token de robô do Telegram`
- `SECRET`: `senha no endereço do banco`
- `SECRET`: `senha escrita no código`
- `SECRET`: `token partido em dois textos`
- `SECRET`: `token em arquivo UTF-16, comum no PowerShell`
- `ENV_FILE`: `prod.env: nome antes da extensão`
- `ENV_FILE`: `.envrc: do direnv`
- `ENV_FILE`: `.ENV: em maiúsculas`
- `ENV_FILE`: `.env~: cópia do editor`
- `MERGE_CONFLICT`: `marcas sem nome de ramo`
- `MERGE_CONFLICT`: `sobrou só o fim`
- `MERGE_CONFLICT`: `sobrou só o começo`
- `PYTHON_SYNTAX`: `return fora de função`
- `PYTHON_SYNTAX`: `break fora de laço`
- `PYTHON_SYNTAX`: `argumento repetido`
- `PYTHON_SYNTAX`: `await fora de função assíncrona`
- `PYTHON_SYNTAX`: `programa Python sem extensão`
- `PYTHON_SYNTAX`: `extensão .pyw`
- `UNDECLARED_DEPENDENCY`: `em try que não trata a falta`
- `UNDECLARED_DEPENDENCY`: `arquivo de mesmo nome em pasta sem relação`
- `UNDECLARED_DEPENDENCY`: `em caderno Jupyter`
- `UNDECLARED_DEPENDENCY`: `chamada por importlib`
- `UNDECLARED_DEPENDENCY`: `em JavaScript, ausente do package.json`
- `MODULE_NOT_FOUND`: `sinal: py_modules no setup.py`
- `MODULE_NOT_FOUND`: `importação relativa`
- `MODULE_NOT_FOUND`: `importação relativa do próprio pacote`
- `MODULE_NOT_FOUND`: `submódulo de pacote que existe`
- `DUPLICATE_JSON_KEY`: `em configuração com comentários`
- `DUPLICATE_JSON_KEY`: `em arquivo .geojson`
- `DUPLICATE_JSON_KEY`: `em linha de arquivo .jsonl`
- `INVALID_JSON`: `valor NaN`
- `INVALID_JSON`: `comentário no package.json`
- `INVALID_JSON`: `bytes que não são UTF-8`
- `INVALID_JSON`: `caderno Jupyter cortado`
- `INVALID_JSON`: `escrito em UTF-16 e cortado`
- `LICENSE_CLAIM_WITHOUT_FILE`: `README: frase em português`
- `LICENSE_CLAIM_WITHOUT_FILE`: `README: Licença: MIT`
- `LICENSE_CLAIM_WITHOUT_FILE`: `README: título e nome em linhas separadas`
- `LICENSE_CLAIM_WITHOUT_FILE`: `README: AGPL`
- `LICENSE_CLAIM_WITHOUT_FILE`: `README: Creative Commons`
- `LICENSE_CLAIM_WITHOUT_FILE`: `README.rst`
- `LICENSE_CLAIM_WITHOUT_FILE`: `campo no package.json`
- `LICENSE_CLAIM_WITHOUT_FILE`: `campo no pyproject.toml`
- `BROKEN_LINK`: `imagem dentro de link`
- `BROKEN_LINK`: `por referência`
- `BROKEN_LINK`: `etiqueta HTML`
- `BROKEN_LINK`: `imagem HTML`
- `BROKEN_LINK`: `seção que não existe`
- `BROKEN_LINK`: `em arquivo .rst`
- `NO_LICENSE`: `arquivo LICENSE vazio`
- `NO_LICENSE`: `LICENSE com texto a preencher`
- `NO_LICENSE`: `programa chamado license.py`
- `NO_LICENSE`: `programa chamado license-checker.js`

## Alarmes falsos (33)

Não há defeito dessa regra e o auditor avisou.

- `SECRET`: `token preenchido com x`
- `SECRET`: `chave da AWS preenchida com X`
- `SECRET`: `corpo da chave é um aviso para preencher`
- `ENV_FILE`: `.env.schema: só nomes`
- `ENV_FILE`: `.env.md: documentação`
- `MERGE_CONFLICT`: `aula sobre conflitos, em bloco de código`
- `MERGE_CONFLICT`: `texto de teste dentro de aspas triplas`
- `PYTHON_SYNTAX`: `modelo do cookiecutter`
- `UNDECLARED_DEPENDENCY`: `declarada no cabeçalho do próprio script (PEP 723)`
- `UNDECLARED_DEPENDENCY`: `skimage vem do pacote scikit-image`
- `UNDECLARED_DEPENDENCY`: `OpenSSL vem do pacote pyOpenSSL`
- `UNDECLARED_DEPENDENCY`: `magic vem do pacote python-magic`
- `UNDECLARED_DEPENDENCY`: `MySQLdb vem do pacote mysqlclient`
- `UNDECLARED_DEPENDENCY`: `google.protobuf vem do pacote protobuf`
- `UNDECLARED_DEPENDENCY`: `win32api vem do pacote pywin32`
- `UNDECLARED_DEPENDENCY`: `só para anotação de tipos`
- `MODULE_NOT_FOUND`: `gerado na instalação, como o README explica`
- `MODULE_NOT_FOUND`: `texto compara com uma biblioteca chamando-a de .py`
- `INVALID_JSON`: `tsconfig.json com vírgula final, que o TypeScript aceita`
- `INVALID_JSON`: `modelo do cookiecutter com extensão .json`
- `LICENSE_CLAIM_WITHOUT_FILE`: `o texto existe em MIT-LICENSE.txt`
- `LICENSE_CLAIM_WITHOUT_FILE`: `o texto existe em LICENSES/MIT.txt`
- `LICENSE_CLAIM_WITHOUT_FILE`: `licença de um componente, não do projeto`
- `LICENSE_CLAIM_WITHOUT_FILE`: `MIT é a universidade`
- `BROKEN_LINK`: `código entre crases duplas`
- `BROKEN_LINK`: `bloco recuado`
- `BROKEN_LINK`: `comentário HTML`
- `BROKEN_LINK`: `colchete com escape`
- `BROKEN_LINK`: `parênteses no nome`
- `NO_LICENSE`: `texto em MIT-LICENSE.txt`
- `NO_LICENSE`: `texto em LICENSES/MIT.txt`
- `NO_LICENSE`: `texto em LICENCA.txt`
- `NO_LICENSE`: `texto em LICENÇA.md`

## Linha errada (5)

O defeito foi encontrado, no arquivo certo, com o número de linha errado.

- `DUPLICATE_JSON_KEY`: `em linhas diferentes`
- `DUPLICATE_JSON_KEY`: `objeto interno`
- `DUPLICATE_JSON_KEY`: `objeto dentro de lista`
- `DUPLICATE_JSON_KEY`: `mesma chave escrita com escape`
- `DUPLICATE_JSON_KEY`: `dependência repetida no package.json`

## Avisos de outra regra (0)

Ao testar esta forma, outra regra avisou sem motivo, ou a mesma regra apontou outro arquivo. Estes casos não entram na tabela.

Nenhum caso.

## Repetir

```bash
python3 claude_audit_score.py
```

O comando refaz a medição e mostra esta página. Nenhum valor secreto gerado para o teste aparece nela.
