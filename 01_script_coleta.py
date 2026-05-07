import requests
import pandas as pd
import time
from datetime import datetime

# --- CONFIGURAÇÃO ---
GITHUB_TOKEN = "SEU_TOKEN_AQUI"
HEADERS = {"Authorization": f"Bearer {GITHUB_TOKEN}"}
URL_API = "https://api.github.com/graphql"

# --- QUERIES GRAPHQL ---

QUERY_REPOS = """
query($cursor: String) {
  search(query: "stars:>1000 sort:stars-desc", type: REPOSITORY, first: 50, after: $cursor) {
    pageInfo { hasNextPage, endCursor }
    nodes {
      ... on Repository {
        owner { login }
        name
        pullRequests(states: [MERGED, CLOSED]) {
          totalCount
        }
      }
    }
  }
}
"""

QUERY_PRS = """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: [MERGED, CLOSED], first: 50, after: $cursor, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage, endCursor }
      nodes {
        state
        createdAt
        closedAt
        mergedAt
        bodyText
        additions
        deletions
        changedFiles
        reviews { totalCount }
        comments { totalCount }
        participants { totalCount }
      }
    }
  }
}
"""

def run_query(query, variables):
    response = requests.post(URL_API, json={'query': query, 'variables': variables}, headers=HEADERS)
    if response.status_code == 200:
        return response.json()
    else:
        # Lida com Rate Limit de forma simples
        if response.status_code == 403:
            print("Rate limit atingido. Aguardando 1 minuto...")
            time.sleep(60)
            return run_query(query, variables)
        raise Exception(f"Erro na API: {response.status_code}\n{response.text}")

def get_duration_hours(start_str, end_str):
    if not start_str or not end_str: return 0
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    start = datetime.strptime(start_str, fmt)
    end = datetime.strptime(end_str, fmt)
    return (end - start).total_seconds() / 3600

# --- PROCESSO DE COLETA ---

def collect_dataset():
    dataset = []
    repo_cursor = None
    repos_count = 0
    target_repos = 200
    prs_per_repo_limit = 200  # <--- LIMITE DEFINIDO AQUI

    print(f"--- Iniciando coleta: {target_repos} repositórios, max {prs_per_repo_limit} PRs/repo ---")

    while repos_count < target_repos:
        repo_data = run_query(QUERY_REPOS, {"cursor": repo_cursor})
        repos = repo_data['data']['search']['nodes']
        
        for repo in repos:
            if repos_count >= target_repos: break
            
            owner = repo['owner']['login']
            name = repo['name']
            
            if repo['pullRequests']['totalCount'] < 100:
                continue

            repos_count += 1
            print(f"[{repos_count}/{target_repos}] Processando: {owner}/{name}...")

            pr_cursor = None
            prs_collected_in_repo = 0  # <--- CONTADOR PARA O REPOSITÓRIO ATUAL

            while prs_collected_in_repo < prs_per_repo_limit:
                pr_res = run_query(QUERY_PRS, {"owner": owner, "name": name, "cursor": pr_cursor})
                
                # Verificação de segurança caso o repositório retorne erro ou esteja vazio
                if not pr_res['data']['repository']: break
                
                pr_nodes = pr_res['data']['repository']['pullRequests']['nodes']
                if not pr_nodes: break

                for pr in pr_nodes:
                    # Filtros de Metodologia
                    if pr['reviews']['totalCount'] < 1:
                        continue

                    final_date = pr['mergedAt'] if pr['mergedAt'] else pr['closedAt']
                    duration = get_duration_hours(pr['createdAt'], final_date)
                    
                    if duration <= 1.0:
                        continue

                    # Se passou nos filtros, adiciona e incrementa o contador local
                    dataset.append({
                        'repository': f"{owner}/{name}",
                        'state': pr['state'],
                        'additions': pr['additions'],
                        'deletions': pr['deletions'],
                        'changed_files': pr['changedFiles'],
                        'analysis_time_h': round(duration, 2),
                        'body_length': len(pr['bodyText']) if pr['bodyText'] else 0,
                        'num_comments': pr['comments']['totalCount'],
                        'num_participants': pr['participants']['totalCount'],
                        'num_reviews': pr['reviews']['totalCount']
                    })
                    
                    prs_collected_in_repo += 1
                    
                    # Interrompe o loop de nodes se atingir 200
                    if prs_collected_in_repo >= prs_per_repo_limit:
                        break

                # Paginação de PRs
                pr_info = pr_res['data']['repository']['pullRequests']['pageInfo']
                if not pr_info['hasNextPage']: 
                    break
                pr_cursor = pr_info['endCursor']

            print(f"   -> Coletados {prs_collected_in_repo} PRs válidos.")

        # Paginação de Repositórios
        repo_info = repo_data['data']['search']['pageInfo']
        if not repo_info['hasNextPage']: break
        repo_cursor = repo_info['endCursor']

    # Exportação Final
    df = pd.DataFrame(dataset)
    df.to_csv("github_prs_raw_data.csv", index=False)
    print(f"\nConcluído! Total de PRs no dataset: {len(df)}")

if __name__ == "__main__":
    collect_dataset()