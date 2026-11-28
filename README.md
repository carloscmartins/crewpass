# CrewPass

Plataforma web para credenciamento e controle de entrada/saída de equipes operacionais de eventos. Leia `PRD.md` antes de alterar o escopo do produto. As referências de interface estão em `Design-Reference/lamborghini/`.

## Requisitos

- Python 3.12+ (o projeto segue Django 6.0).
- Node.js e npm para compilar Tailwind CSS.

## Desenvolvimento local (PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:DJANGO_DEBUG = 'true'
python -m pip install -r requirements.txt
npm install
npm run build:css
npm run build:js
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Em outro terminal, `npm run watch:css` recompila o CSS durante o desenvolvimento. Testes: `python manage.py test`.

## Testar com dados fictícios

Na pasta do projeto, com as dependências instaladas, execute no PowerShell:

```powershell
$env:DJANGO_DEBUG = 'true'
$env:DJANGO_DATABASE_NAME = 'crewpass-demo.sqlite3'
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo --portaria
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8765
```

Abra [a demonstração local](http://127.0.0.1:8765/). O arquivo SQLite da demonstração é separado de `db.sqlite3`. As alterações feitas durante o teste ficam disponíveis na próxima execução.

| Perfil | E-mail | Senha local |
|---|---|---|
| Gestor | `demo@crewpass.local` | `demo12345` |
| Portaria | `portaria@crewpass.local` | `demo12345` |

1. Como gestor, abra **Eventos → Evento Demo → Equipe e pulseiras**. Cadastre um profissional e use a ação exibida para emitir a credencial.
2. Use **Adicionar pessoa** e pesquise pelo nome para incluir **Clara Demo**. **Bruno Demo** já faz parte da equipe e está pronto para receber uma credencial.
3. O operador com um único evento autorizado entra diretamente na portaria. Procure **Ana Demo**, selecione o nome e confirme a entrada. Ao pesquisar Ana novamente, a ação sugerida será saída.
4. Para testar o QR, abra a visualização de impressão da credencial de Ana como gestor e apresente o código à câmera da portaria. Ao substituir a credencial, o QR anterior perde a validade e a próxima ação continua baseada no histórico de Ana.

Configure `DJANGO_SECRET_KEY`, `DJANGO_DEBUG` e `DJANGO_ALLOWED_HOSTS` como variáveis de ambiente. `DJANGO_DEBUG` fica desativado por padrão; em desenvolvimento, habilite-o como acima para usar a chave local insegura. Com debug desativado, a chave é obrigatória, HTTPS é forçado e os cookies de sessão/CSRF ficam marcados como seguros. Crie organizações e associações de usuários pelo `/admin/`; o dashboard só mostra organizações com associação ativa.

Em desenvolvimento (`DJANGO_DEBUG=true`), `Origin: null` é aceito por padrão somente para hosts locais, para compatibilidade com pré-visualizações incorporadas; o token CSRF continua obrigatório. Desative essa exceção com `DJANGO_ALLOW_NULL_ORIGIN=false`. Configure origens adicionais confiáveis em `DJANGO_CSRF_TRUSTED_ORIGINS`, separadas por vírgula, somente quando necessário.
