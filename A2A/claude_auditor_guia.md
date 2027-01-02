# Auditor de repositórios: guia rápido

O auditor lê uma pasta de projeto e escreve um relatório em português com o que precisa de atenção: possíveis credenciais expostas, arquivos que não abrem, bibliotecas não declaradas, links quebrados e falta de licença. É um arquivo só, `auditor.py`. Ele não instala nada, não usa a rede, não executa o código auditado e não grava nada por conta própria.

## 1. O que você precisa

Linux ou macOS, com Python 3.11 ou mais novo. No Windows, use o WSL. Os testes foram feitos em Linux.

Salve o arquivo recebido com o nome `auditor.py`, em uma pasta vazia e fora do projeto que será auditado. Abra o terminal nessa pasta e veja os comandos disponíveis:

```bash
python3 auditor.py --help
```

Para saber se o arquivo é o original, rode o comando abaixo e compare a primeira linha com o código que o autor publicou ou enviou por outro caminho. As linhas seguintes identificam cada parte do auditor.

```bash
python3 auditor.py --versao
```

## 2. Teste com um exemplo

Estes comandos criam um projeto pequeno, com quatro problemas de propósito:

```bash
mkdir exemplo
echo 'import requests' > exemplo/app.py
touch exemplo/config.json
echo '[Manual](manual.md)' > exemplo/README.md
```

Gere o relatório e veja o resumo:

```bash
python3 auditor.py exemplo > relatorio.md
grep '^|' relatorio.md
```

Deve aparecer:

```text
| Gravidade | Observado | Indício | Total |
|---|---|---|---|
| Alta | 1 | 0 | 1 |
| Média | 1 | 1 | 2 |
| Baixa | 1 | 0 | 1 |
```

E estes são os quatro achados:

```bash
grep -E '^- .*(linha [0-9]+|pasta inteira): ' relatorio.md
```

```text
- `config.json`, linha 1: `the file is empty`
- `app.py`, linha 1: `imports requests; the project has no dependency file`
- pasta inteira: `no license file at the root`
- `README.md`, linha 1: `target not found: manual.md`
```

O texto da evidência vem em inglês. No relatório, cada achado traz em português o que significa e o que fazer.

## 3. Use no seu projeto

Troque `exemplo` pelo caminho da sua pasta. Guarde o relatório fora dela, para que ele não entre na próxima auditoria.

Leia os achados nesta ordem: gravidade alta, média e baixa. **Observado** quer dizer que o problema foi visto no próprio arquivo. **Indício** quer dizer que a regra pode errar: confirme antes de agir. Se o relatório abrir com "Auditoria incompleta", alguma parte não pôde ser lida, e ele diz qual.

Se uma credencial for real, troque-a no serviço. Apagar do arquivo não basta.

Antes de enviar o relatório a alguém, leia-o inteiro. Os valores são ocultados por formatos conhecidos, e um formato desconhecido pode escapar.

## 4. Confira um relatório

Este comando refaz a auditoria e compara com o relatório guardado:

```bash
python3 auditor.py exemplo --verify relatorio.md
```

```text
IGUAL: o relatório corresponde a esta pasta e a estas ferramentas
```

Se a pasta, o auditor ou a versão do Python mudar, a resposta passa a ser `DIFERENTE`. A conferência não diz quem escreveu o relatório.

No fim do relatório, a parte "Como reproduzir" cita as ferramentas separadas que formam o auditor (`claude_audit_...py`). Com o arquivo único, use os comandos deste guia. O código do segundo comando é o mesmo que sai daqui:

```bash
python3 auditor.py exemplo --json | sha256sum
```

No macOS, troque `sha256sum` por `shasum -a 256`.

## 5. Vários projetos de uma vez

Se cada subpasta for um projeto, um só relatório mostra por onde começar:

```bash
mkdir -p projetos/vazio
cp -r exemplo projetos/loja
python3 auditor.py --conjunto projetos > conjunto.md
grep '^|' conjunto.md
```

```text
| O que foi achado | Casos | Projetos |
|---|---|---|
| 1. Corrigir primeiro | 1 | 1 |
| 2. Conferir | 0 | 0 |
| 3. Licença | 2 | 2 |
| 4. Instalação e links | 2 | 1 |
```

## 6. Limites

- Ele encontra só o que suas regras conhecem. Pode haver achado falso e pode haver problema não encontrado. Ainda não há medição de quantas vezes ele acerta.
- Ele lê os arquivos atuais, não o histórico do git. Uma senha apagada pode continuar no histórico.
- Não avalia a arquitetura e não prova que o projeto seja seguro.
- Relatório sem achados não é certificado.

## 7. Licença

O auditor é distribuído sob a licença MIT, sem garantia. O texto completo está dentro do arquivo:

```bash
python3 auditor.py --licenca
```

Este guia também está dentro dele: `python3 auditor.py --guia`.
