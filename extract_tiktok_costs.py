# -*- coding: utf-8 -*-
"""
Script para extrair custos de anúncios do TikTok Ads
Executa de hora em hora via GitHub Actions
"""

import requests
import json
import time
import os
from datetime import datetime, timedelta
import logging

# Verificar se psycopg2 está disponível
try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
    PSYCOPG2_AVAILABLE = True
except ImportError:
    PSYCOPG2_AVAILABLE = False
    print("⚠️ psycopg2 não está instalado")

# Configuração de logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler()]
)
logger = logging.getLogger(__name__)

# ===== CONFIGURAÇÕES DO TIKTOK ADS (HARDCODED) =====
TIKTOK_ACCESS_TOKEN = "51d21d578ae93d56dc8213cfb06643c67305f173"
ADVERTISER_IDS = ["7558473731337666577", "7478399227249721360"]
TIKTOK_API_BASE_URL = "https://business-api.tiktok.com/open_api/v1.3/"

# ===== CONFIGURAÇÕES DO BANCO DE DADOS (HARDCODED) =====
DB_CONFIG = {
    'host': 'upbet-internal-db.cluster-cb0euygiw7s8.sa-east-1.rds.amazonaws.com',
    'port': 5432,
    'database': 'dadosmkt',
    'user': 'postgres',
    'password': '4N4k1Sn0cSVx',
    'sslmode': 'require'
}

# ===== CONFIGURAÇÕES DE DATA =====
hoje = datetime.now()
data_inicio = (hoje - timedelta(days=1)).strftime('%Y-%m-%d')
data_fim = hoje.strftime('%Y-%m-%d')

class TikTokCostExtractor:
    """Cliente para extrair custos do TikTok Ads"""
    
    def __init__(self, access_token):
        self.access_token = access_token
        self.headers = {
            'Access-Token': self.access_token,
            'Content-Type': 'application/json'
        }
    
    def get_campaign_performance(self, advertiser_id, start_date, end_date):
        """Busca métricas de performance por campanha"""
        logger.info("Obtendo dados de performance de campanhas...")
        
        try:
            url = f"{TIKTOK_API_BASE_URL}report/integrated/get/"
            all_campaign_data = []
            page = 1
            max_pages = 10
            
            while page <= max_pages:
                params = {
                    "advertiser_id": str(advertiser_id),
                    "start_date": start_date,
                    "end_date": end_date,
                    "data_level": "AUCTION_CAMPAIGN",
                    "dimensions": json.dumps(["campaign_id", "stat_time_day"]),
                    "metrics": json.dumps(["spend", "impressions", "clicks"]),
                    "report_type": "BASIC",
                    "page": page,
                    "page_size": 50
                }
                
                response = requests.get(url, headers=self.headers, params=params)
                
                if response.status_code == 200:
                    data = response.json()
                    if data.get('code') == 0:
                        page_info = data.get('data', {}).get('page_info', {})
                        raw_campaign_data = data.get('data', {}).get('list', [])
                        
                        logger.info(f"Página {page}: {len(raw_campaign_data)} registros")
                        
                        if raw_campaign_data:
                            for item in raw_campaign_data:
                                metrics = item.get('metrics', {})
                                dimensions = item.get('dimensions', {})
                                converted_item = {}
                                converted_item.update(dimensions)
                                converted_item.update(metrics)
                                all_campaign_data.append(converted_item)
                        
                        if page >= page_info.get('total_page', 1):
                            break
                        
                        page += 1
                        time.sleep(0.5)
                    else:
                        logger.error(f"Erro: {data.get('message')}")
                        break
                else:
                    logger.error(f"Erro HTTP: {response.status_code}")
                    break
            
            logger.info(f"Total: {len(all_campaign_data)} registros")
            return all_campaign_data
                
        except Exception as e:
            logger.error(f"Exceção: {e}")
            return []
    
    def get_campaigns_basic_info(self, advertiser_id):
        """Busca informações básicas das campanhas"""
        fields_list = ["campaign_id", "campaign_name", "operation_status"]
        params = {
            'advertiser_id': advertiser_id,
            'fields': json.dumps(fields_list)
        }
        
        try:
            url = f"{TIKTOK_API_BASE_URL}campaign/get/"
            response = requests.get(url, headers=self.headers, params=params)
            response.raise_for_status()
            
            data = response.json()
            if data.get('code') == 0:
                campaigns = data.get('data', {}).get('list', [])
                logger.info(f"Encontradas {len(campaigns)} campanhas")
                return campaigns
            else:
                logger.error(f"Erro: {data.get('message')}")
                return []
                
        except Exception as e:
            logger.error(f"Erro: {e}")
            return []

def get_database_connection():
    """Conecta ao banco de dados PostgreSQL"""
    if not PSYCOPG2_AVAILABLE:
        logger.error("psycopg2 não disponível")
        return None
        
    try:
        logger.info("Conectando ao banco de dados...")
        conn = psycopg2.connect(**DB_CONFIG, cursor_factory=RealDictCursor)
        logger.info("Conexão estabelecida")
        return conn
    except Exception as e:
        logger.error(f"Erro ao conectar: {e}")
        return None

def insert_data_to_database(performance_data, campaigns_info):
    """Insere dados na tabela custo_tiktok"""
    if not performance_data:
        logger.info("Nenhum dado para inserir")
        return 0
    
    conn = get_database_connection()
    if not conn:
        return 0
    
    # Criar mapeamento de campaign_id para nome
    campaign_names = {}
    if campaigns_info:
        for campaign in campaigns_info:
            campaign_names[str(campaign.get('campaign_id', ''))] = campaign.get('campaign_name', 'Nome não encontrado')
    
    inserted_count = 0
    updated_count = 0
    skipped_count = 0
    
    try:
        cursor = conn.cursor()
        
        for item in performance_data:
            campaign_id = str(item.get('campaign_id', ''))
            campaign_name = campaign_names.get(campaign_id, f'Campaign {campaign_id}')
            
            data = item.get('stat_time_day', '')
            custo = float(item.get('spend', 0) or 0)
            impressoes = int(item.get('impressions', 0) or 0)
            cliques = int(item.get('clicks', 0) or 0)
            
            # Ignorar campanhas com valores zerados
            if custo == 0 and impressoes == 0 and cliques == 0:
                skipped_count += 1
                continue
            
            # Verificar se já existe
            check_sql = "SELECT data FROM custo_tiktok WHERE data = %s AND campanha = %s"
            cursor.execute(check_sql, (data, campaign_name))
            existing = cursor.fetchone()
            
            if existing:
                # Atualizar
                update_sql = """
                UPDATE custo_tiktok 
                SET custo = %s, impressoes = %s, cliques = %s
                WHERE data = %s AND campanha = %s
                """
                cursor.execute(update_sql, (custo, impressoes, cliques, data, campaign_name))
                updated_count += 1
            else:
                # Inserir
                insert_sql = """
                INSERT INTO custo_tiktok (data, campanha, custo, impressoes, cliques)
                VALUES (%s, %s, %s, %s, %s)
                """
                cursor.execute(insert_sql, (data, campaign_name, custo, impressoes, cliques))
                inserted_count += 1
        
        conn.commit()
        logger.info(f"Inseridos: {inserted_count} | Atualizados: {updated_count} | Ignorados: {skipped_count}")
        return inserted_count + updated_count
        
    except Exception as e:
        logger.error(f"Erro ao inserir: {e}")
        conn.rollback()
        return 0
    finally:
        if conn:
            conn.close()

def main():
    """Função principal"""
    logger.info("=== EXTRAÇÃO DE CUSTOS TIKTOK ADS ===")
    logger.info(f"Período: {data_inicio} a {data_fim}")
    logger.info(f"Contas: {ADVERTISER_IDS}")
    
    # Inicializar extrator
    extractor = TikTokCostExtractor(TIKTOK_ACCESS_TOKEN)
    
    # Processar cada advertiser
    for advertiser_id in ADVERTISER_IDS:
        logger.info(f"\nProcessando advertiser: {advertiser_id}")
        
        # Buscar informações das campanhas
        campaigns_info = extractor.get_campaigns_basic_info(advertiser_id)
        
        # Buscar performance
        campaign_performance = extractor.get_campaign_performance(
            advertiser_id, data_inicio, data_fim
        )
        
        if campaign_performance:
            # Inserir no banco
            insert_data_to_database(campaign_performance, campaigns_info)
        
        time.sleep(2)
    
    logger.info("\n=== EXTRAÇÃO CONCLUÍDA ===")
    return True

if __name__ == "__main__":
    success = main()
    if not success:
        exit(1)
