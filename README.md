# Nosso Financeiro — Streamlit

Python 3.10+. Execute na raiz do projeto:

```
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

No Streamlit Community Cloud, publique os arquivos em um repositorio privado e selecione app.py como entrypoint. Configure acesso privado antes de importar dados financeiros. O aplicativo inicia vazio. Importe o JSON da V1.6 na pagina Backup.

**Persistencia:** os dados ficam em st.session_state, isolados por sessao. Exporte o JSON antes de fechar ou recarregar a pagina. Para uso compartilhado e permanente, implemente autenticacao e banco de dados com controle de acesso; nao use um JSON global no servidor.

finance.py contem as regras de negocio; app.py contem a interface. O tema fica em .streamlit/config.toml. A interface usa widgets nativos e CSS apenas para estilo. A versao nao foi executada no Streamlit neste ambiente (dependencia indisponivel). Testes de interface e paridade integral ainda necessarios.

## Integracao Google Sheets - somente leitura

Execute `python -m pip install -r requirements.txt` e `python -m streamlit run app.py`.
Use Python 3.11 ou superior. Reinicie o processo anterior antes de abrir esta versao.
`python test_api.py` testa a API; `python -m unittest -v` executa os testes locais sem rede.
O arquivo secrets.toml e privado. A configuracao local verify_ssl=false foi mantida a pedido; use true em producao e substitua o token exposto. Nao publique o ZIP com credenciais.
Saldos sem data entram no patrimonio atual, mas nao no grafico historico. Vencimentos desconhecidos permanecem sem data. Nenhuma gravacao na planilha foi habilitada.

## Gravacao Google Sheets

Copie seu secrets.toml local para .streamlit (nao incluido no ZIP). Use TLS
verificado em producao. Troque o token anteriormente compartilhado.
A API existente deve ter save_state e o servico avancado Google Sheets habilitado.
Antes de testar, faca uma copia privada da planilha. Teste primeiro nessa copia,
com uma implantacao separada apontando para ela. Nao edite a planilha manualmente
em paralelo ao aplicativo: a revisao protege apenas gravacoes via API.
Cada operacao envia o snapshot relacional com revision e operation_id. Em caso
 de falha, a interface restaura o ultimo estado confirmado e bloqueia novas
 gravacoes ate a sincronizacao manual. Nao repita uma operacao sem conferir
 se ela foi aplicada. Importacao e reset permanecem bloqueados.
Execute python -m unittest -v. Os testes nao acessam a API real.
