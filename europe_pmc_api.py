import requests

class EuropePMCClient:
    """Europe PMC API client"""
    def __init__(self, api_key: str = None):
        self.api_key = api_key
        self.base_url = "https://www.europepmc.org/rest/search"
        self.headers = {
            "Accept": "application/json"
        }
        if api_key:
            self.headers["Authorization"] = f"Bearer {api_key}"

    def search(self, query: str, max_results: int = 10) -> dict:
        """Search Europe PMC for biomedical literature"""
        params = {
            "query": query,
            "fl": "title,auths,doi,pmcid,abstract",
            "rows": max_results,
            "wt": "json"
        }
        
        response = requests.get(
            self.base_url,
            headers=self.headers,
            params=params
        )
        response.raise_for_status()
        return response.json()

    def get_document(self, pmcid: str) -> dict:
        """Get full document by PMC ID"""
        doc_url = f"https://www.europepmc.org/rest/pmcid/{pmcid}"
        params = {
            "format": "json"
        }
        response = requests.get(doc_url, headers=self.headers, params=params)
        response.raise_for_status()
        return response.json()
