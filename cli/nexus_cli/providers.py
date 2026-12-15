from app.providers.registry import get_active_provider_config, list_provider_configs


def get_provider(db, provider_id):
    configs = list_provider_configs(db)
    if provider_id:
        selected = next((cfg for cfg in configs if cfg.id == provider_id), None)
        if not selected:
            raise ValueError(f"Provedor nao encontrado: {provider_id}")
        return selected
    return get_active_provider_config(db)
