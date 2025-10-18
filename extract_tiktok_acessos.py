# -*- coding: utf-8 -*-
"""
Script para extrair dados de acessos do Databricks e inserir no PostgreSQL
Busca registros com tag_tipo_4 LIKE 'tiktokads%'
"""

import requests
import json
import time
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

# ===== CONFIGURAÇÕES DO DATABRICKS =====
import os
DATABRICKS_HOST = os.getenv('DATABRICKS_HOST', "https://dbc-511de5d6-4072.cloud.databricks.com")
DATABRICKS_TOKEN = os.getenv('DATABRICKS_TOKEN')  # Obrigatório via env var
DATABRICKS_TABLE = "dev_gld_chameleon.marketing.tb_mkt_tracking"
DATABRICKS_WAREHOUSE_ID = "f5359b9c19596113"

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

class DatabricksClient:
    """Cliente para executar queries no Databricks"""
    
    def __init__(self, host, token):
        self.host = host.rstrip('/')
        self.token = token
        self.headers = {
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json'
        }
    
    def execute_query(self, sql_query):
        """Executa uma query SQL no Databricks usando SQL Warehouse"""
        try:
            # Endpoint para executar query (SQL Execution API)
            url = f"{self.host}/api/2.0/sql/statements"
            
            payload = {
                "statement": sql_query,
                "warehouse_id": DATABRICKS_WAREHOUSE_ID,
                "wait_timeout": "30s"
            }
            
            logger.info("Executando query no Databricks...")
            response = requests.post(url, headers=self.headers, json=payload)
            
            if response.status_code == 200:
                data = response.json()
                
                # Verificar se a query foi executada com sucesso
                if data.get('status', {}).get('state') == 'SUCCEEDED':
                    # Extrair resultados
                    result = data.get('result', {})
                    
                    # Obter colunas do manifest (nível superior)
                    manifest = data.get('manifest', {})
                    schema = manifest.get('schema', {})
                    columns = [col['name'] for col in schema.get('columns', [])]
                    
                    # Obter dados das linhas
                    data_array = result.get('data_array', [])
                    rows = []
                    
                    for row_values in data_array:
                        if isinstance(row_values, list) and len(row_values) == len(columns):
                            rows.append(dict(zip(columns, row_values)))
                    
                    logger.info(f"Query executada com sucesso: {len(rows)} registros")
                    return rows
                else:
                    logger.error(f"Erro na execução: {data.get('status', {}).get('state')}")
                    logger.error(f"Resposta completa: {json.dumps(data, indent=2)}")
                    return []
            else:
                logger.error(f"Erro HTTP: {response.status_code}")
                logger.error(f"Resposta: {response.text}")
                return []
                
        except Exception as e:
            logger.error(f"Exceção ao executar query: {e}")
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

def insert_acessos_to_database(acessos_data):
    """Insere dados na tabela acessos_tiktok"""
    if not acessos_data:
        logger.info("Nenhum dado para inserir")
        return 0
    
    conn = get_database_connection()
    if not conn:
        return 0
    
    inserted_count = 0
    skipped_count = 0
    
    try:
        cursor = conn.cursor()
        
        for item in acessos_data:
            clickid = item.get('clickid', '').strip()
            external_id = item.get('external_id', '').strip()
            data_e_hora = item.get('data_e_hora')
            
            # Validar dados obrigatórios
            if not external_id:
                skipped_count += 1
                continue
            
            # Verificar se já existe (pela chave única external_id)
            check_sql = "SELECT external_id FROM acessos_tiktok WHERE external_id = %s"
            cursor.execute(check_sql, (external_id,))
            existing = cursor.fetchone()
            
            if existing:
                # Ignorar/pular se já existe
                skipped_count += 1
                continue
            
            # Inserir novo registro
            insert_sql = """
            INSERT INTO acessos_tiktok (clickid, external_id, data_e_hora, ip)
            VALUES (%s, %s, %s, NULL)
            """
            cursor.execute(insert_sql, (clickid, external_id, data_e_hora))
            inserted_count += 1
        
        conn.commit()
        logger.info(f"Inseridos: {inserted_count} | Ignorados: {skipped_count}")
        return inserted_count
        
    except Exception as e:
        logger.error(f"Erro ao inserir: {e}")
        conn.rollback()
        return 0
    finally:
        if conn:
            conn.close()

def main():
    """Função principal"""
    logger.info("=== EXTRAÇÃO DE ACESSOS TIKTOK DO DATABRICKS ===")
    logger.info(f"Período: {data_inicio} a {data_fim}")
    
    # Construir query SQL
    sql_query = f"""
    SELECT 
        tag_tipo_4 as clickid,
        user_id as external_id,
        created_at_br as data_e_hora
    FROM {DATABRICKS_TABLE}
    WHERE tag_tipo_4 LIKE 'tiktokads%'
      AND created_at_br >= '{data_inicio} 00:00:00'
      AND created_at_br <= '{data_fim} 23:59:59'
    ORDER BY created_at_br DESC
    """
    
    logger.info(f"Query: {sql_query}")
    
    # Inicializar cliente Databricks
    client = DatabricksClient(DATABRICKS_HOST, DATABRICKS_TOKEN)
    
    # Executar query
    acessos_data = client.execute_query(sql_query)
    
    if acessos_data:
        # Inserir no banco
        insert_acessos_to_database(acessos_data)
    else:
        logger.warning("Nenhum dado retornado do Databricks")
    
    logger.info("\n=== EXTRAÇÃO CONCLUÍDA ===")
    return True

if __name__ == "__main__":
    success = main()
    if not success:
        exit(1)
