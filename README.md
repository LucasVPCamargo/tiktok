# TikTok Ads - Extração Automática de Custos

Extrai dados de custos, impressões e cliques do TikTok Ads e salva no PostgreSQL.

## 🚀 Execução

- **Automático**: De hora em hora via GitHub Actions
- **Manual**: Actions → TikTok Ads - Extração de Custos → Run workflow

## 📊 Dados Coletados

- **data**: Data de referência
- **campanha**: Nome da campanha
- **custo**: Custo em R$
- **impressoes**: Total de impressões
- **cliques**: Total de cliques

## 🎯 Contas Monitoradas

- `7558473731337666577`
- `7478399227249721360`

## 📅 Período

- Últimos 3 dias

## 🗄️ Destino

- Banco: `dadosmkt`
- Tabela: `custo_tiktok`

## ⚙️ Funcionalidades

- ✅ Ignora campanhas sem atividade (valores zerados)
- ✅ Atualiza registros existentes
- ✅ Execução automatizada de hora em hora

---

**Última atualização:** 18 de outubro de 2025
