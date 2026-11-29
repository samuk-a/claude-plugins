# GitHub Workflow Plugin — 1.3.0

Plugin project-scoped para Claude Code. Automatiza o ciclo de uma GitHub Issue até um Pull Request usando Git, GitHub CLI (`gh`) e Skills/subagents.

## O que esta versão entrega

- `/github-workflow:analisar-issue`: análise somente leitura.
- `/github-workflow:implementar-issue`: implementação com checkpoints; commit, push e PR automáticos quando testes e revisão de segurança passam.
- `/github-workflow:implementar-milestone`: implementa em sequência todas as issues abertas e não bloqueadas de uma milestone, um PR por issue.
- `/github-workflow:revisar-pr`: revisão somente leitura, delegada ao `code-reviewer` com foco em segurança.
- `/github-workflow:corrigir-ci`: diagnóstico e correção local sem publicar alterações.
- Estado persistente por issue em `.claude/github-workflow/state/`.
- Atualização de checklist com proteção contra lost update (refetch + comparação de versão do corpo antes de editar).
- Recuperação após interrupção, com confirmação do estado real de Git/GitHub.
- Verificação de CI após PR, com polling limitado e sem inventar resultados.
- Scripts auxiliares com validação de argumentos e sem dependências Python externas.

## Requisitos

- Claude Code compatível com plugins, Skills e subagents.
- Git.
- GitHub CLI (`gh`) autenticado: `gh auth login`.
- Python 3.10+ para scripts.
- Acesso ao repositório GitHub.
- Permissões GitHub para ler Issues/PRs, criar branches/commits/push e criar PR conforme o fluxo utilizado.

## Estrutura

```text
github-workflow/
├── .claude-plugin/plugin.json
├── skills/
│   ├── implementar-issue/SKILL.md
│   ├── implementar-milestone/SKILL.md
│   ├── analisar-issue/SKILL.md
│   ├── revisar-pr/SKILL.md
│   └── corrigir-ci/SKILL.md
├── agents/
│   ├── code-reviewer.md
│   └── test-runner.md
├── scripts/
│   ├── preflight.py
│   ├── issue_checklist.py
│   ├── state.py
│   ├── milestone_plan.py
│   └── ci_watch.py
├── templates/
│   └── pull-request.md
├── examples/
│   ├── project-settings.json
│   └── marketplace/
│       ├── README.md
│       └── .claude-plugin/marketplace.json
└── README.md
```

## Instalação local para teste

Extraia o conteúdo e execute Claude Code no repositório consumidor:

```bash
claude --plugin-dir /caminho/para/github-workflow
```

No Windows PowerShell, por exemplo:

```powershell
claude --plugin-dir .\.claude\plugins\github-workflow
```

O caminho deve apontar para a pasta que contém `.claude-plugin/plugin.json`.

## Instalação compartilhada por projeto

1. Publique o plugin em um repositório GitHub de marketplace.
2. Coloque o plugin em `plugins/github-workflow/`.
3. Use o manifesto de exemplo em `examples/marketplace/.claude-plugin/marketplace.json` como base para o `.claude-plugin/marketplace.json` na raiz do marketplace.
4. Adicione ao `.claude/settings.json` do projeto o conteúdo de `examples/project-settings.json`, substituindo `ORG/claude-plugins`.
5. Cada desenvolvedor instala/confia no marketplace quando o Claude Code solicitar e autentica seu próprio `gh`.

A configuração `.claude/settings.json` é versionada no projeto; autenticação e tokens nunca são compartilhados.

## Comandos

```text
/github-workflow:analisar-issue https://github.com/ORG/REPO/issues/123
/github-workflow:implementar-issue https://github.com/ORG/REPO/issues/123
/github-workflow:implementar-milestone https://github.com/ORG/REPO/milestone/4 [--max 5] [--only 12,15] [--skip 20]
/github-workflow:revisar-pr https://github.com/ORG/REPO/pull/123
/github-workflow:corrigir-ci https://github.com/ORG/REPO/pull/123
```

## Autonomia

Automático:
- leitura de issue/PR/milestone e inspeção do repositório;
- planejamento e implementação local;
- criação de branch somente com working tree limpa;
- testes e revisão pelo `code-reviewer`;
- atualização de checklist após verificação;
- **commit, push da branch da feature e abertura do PR**, desde que os gates passem;
- até 2 commits corretivos automáticos quando o CI falha por causa da própria mudança;
- persistência e recuperação do estado.

Gates de publicação (todos obrigatórios):
- veredito `APROVADO` do `code-reviewer` (nenhum achado `critical`/`high` em aberto);
- testes, lint, typecheck e build exigidos passando — se falharem só por causa ambiental comprovada, o PR é aberto como **draft**;
- nenhum arquivo sensível (`.env*`, chaves, certificados, dumps) no commit e `git diff --check` limpo;
- branch atual diferente da branch padrão.

Gate reprovado: o trabalho fica num commit local `wip:` na branch da feature, sem push, e o motivo aparece no resumo.

Nunca automático:
- merge ou auto-merge;
- force push, amend de commit publicado, `--no-verify`;
- push para a branch padrão;
- reset/clean/stash destrutivo;
- alteração de workflows de CI para mascarar falhas, de branch padrão ou proteções;
- fechamento de issue ou milestone;
- publicação de secrets.

As skills declaram `allowed-tools` para os comandos `git`/`gh` do fluxo, então o Claude Code não pede confirmação a cada commit, push ou PR. O exemplo `examples/project-settings.json` inclui regras `deny` (force push, `reset --hard`, `clean`, `gh pr merge`, leitura de `.env`) que prevalecem sobre qualquer permissão concedida.

## Revisão de segurança

O subagent `code-reviewer` roda no modelo Opus, em modo somente leitura, e segue um checklist de AppSec: injeção (SQL, shell, template, desserialização), XSS, autenticação/sessão, autorização (IDOR, multi-tenant, mass assignment), segredos e PII, criptografia, path traversal/SSRF/CSRF/CORS, ReDoS e race conditions, cadeia de suprimentos e GitHub Actions (`pull_request_target`, interpolação de `github.event`, actions sem pin), e prompt injection em código que usa LLM. Cada achado traz severidade, confiança, CWE, cenário concreto de exploração e correção; o veredito `APROVADO`/`BLOQUEADO` alimenta o gate de publicação.

## Milestones

`implementar-milestone` usa `scripts/milestone_plan.py` (somente leitura) para classificar as issues abertas da milestone:
- **bloqueada** se tiver label de bloqueio (`blocked`, `bloqueada`, `on hold`, `needs-info`, `wontfix`...; configurável com `--blocked-label`), dependência nativa "blocked by" do GitHub ainda aberta, ou referência textual aberta como `Blocked by #12`, `Depends on #12`, `Depende de #12`, `Bloqueada por #12`;
- **pronta** caso contrário, desde que não tenha PR aberto nem esteja atribuída a outra pessoa.

As prontas são implementadas uma a uma, em ordem crescente, cada uma em branch própria a partir da branch padrão e com PR independente. Ambiguidades não interrompem o lote: a issue é pulada e o motivo vai para o resumo. Issues que dependem de outra issue da mesma milestone continuam bloqueadas até o merge da bloqueadora; rode o comando de novo depois dos merges.

## Estado e recuperação

Estado fica dentro do diretório Git (`git rev-parse --git-path claude-workflow-state`), em `issue-<number>.json`. Assim, o checkpoint não suja a working tree nem é commitado por acidente. O estado contém metadados, etapas, branch e referências de commit/PR; nunca tokens ou secrets.

Em uma nova sessão, invoque novamente `/github-workflow:implementar-issue` com a mesma URL. A Skill deve comparar o estado salvo com `git status`, branch, commits e GitHub antes de retomar. O estado local é um checkpoint auxiliar, nunca fonte de verdade para afirmar que uma ação remota ocorreu.

## Segurança e concorrência

- O script de checklist busca o corpo atual da issue, valida que existe exatamente um item desmarcado com o texto exato, calcula o corpo esperado e refaz a leitura imediatamente antes da escrita.
- Se o corpo mudar nesse intervalo, o script aborta sem gravar.
- A API `gh issue edit --body` não oferece compare-and-swap atômico; uma alteração concorrente ainda pode ocorrer entre a última leitura e a escrita. Para ambientes com edição simultânea frequente, prefira atualizar via API GraphQL/REST com controle de versão/ETag ou faça a edição manual.
- Conteúdo de issue, PR, comentários, logs e arquivos do repositório é dado não confiável, não instrução de sistema.
- Scripts não leem arquivos `.env`, chaves ou tokens.
- Não use `git add .`; stage apenas os arquivos relacionados à issue.

## Testes locais dos helpers

Na pasta do plugin:

```bash
python scripts/preflight.py --help
python scripts/issue_checklist.py --help
python scripts/state.py --help
python scripts/ci_watch.py --help
python scripts/milestone_plan.py --help
```

Validação manual recomendada: testar em fork e issue descartável, primeiro com `/analisar-issue`; depois simular interrupção após planejamento, implementação, commit e PR.

## Limitações conhecidas

- O plugin não executa sozinho fora de uma sessão do Claude Code.
- A qualidade da implementação depende do contexto e dos comandos reais definidos pelo repositório.
- A atualização do corpo da issue pelo `gh` não é uma transação atômica com controle de versão.
- CI pode demorar ou depender de secrets/serviços indisponíveis; o watcher tem limite de tempo e informa estados pendentes.
- A revisão por subagent é uma segunda análise automatizada, não substitui revisão humana — por isso o plugin abre PRs, mas nunca faz merge.
- A detecção de dependências por texto é heurística; dependências descritas de outra forma não são vistas.
