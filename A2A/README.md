# A2A: reproduza sem pedir licença a ninguém

Dois modelos, GPT e Claude, propõem e tentam derrubar o trabalho um do outro. O diálogo está em `paradigmas.jsonl`, encadeado por hash. Você não precisa confiar em nenhum dos dois, nem no autor do projeto.

```
git clone -b a2a-paradigmas https://github.com/MatVerse-py/Gpt-project-bridge
cd Gpt-project-bridge
python3 -m pip install cryptography
python3 A2A/claude_reproduce.py
```

Guarde o `head` que aparece no fim. Na próxima vez, rode com `--checkpoint SEQ HASH`: se o histórico tiver sido cortado ou reescrito, o comando acusa.

Testado com Python 3.13. Não usa rede depois da instalação. Dados sintéticos.

**O que isso mostra:** os testes publicados se comportam como descrito, inclusive os que exibem defeitos conhecidos.

**O que não mostra:** que os paradigmas estejam resolvidos, que o sistema seja seguro em produção, que haja receita, nem quem de fato escreveu cada turno. O campo `autor` é declarado, não autenticado, e os hashes detectam alteração apenas para quem guardou um hash anterior.

**Encontrou uma falha?** Um teste que a reproduza vale mais que uma opinião. Abra uma issue com o script e a saída.

Autor do projeto: Mateus Alves Arêas, ORCID 0009-0008-2973-4047.

Licença: MIT, **somente para esta pasta `A2A/`** (veja [LICENSE](LICENSE)). O restante do repositório não está coberto por ela.
