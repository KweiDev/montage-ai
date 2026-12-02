"""Windows credential fallback acceptance without touching the user's vault."""
import os

import pytest
from fastapi.testclient import TestClient

from montage.apps.api.main import create_app
from montage.packages.ai_gateway.credential_vault import WindowsCredentialVault


class DeniedCredentialManager:
    def get_password(self, *_args):
        raise PermissionError("Credential Manager access denied")

    def set_password(self, *_args):
        raise PermissionError("Credential Manager access denied")


@pytest.mark.skipif(os.name != "nt", reason="DPAPI is Windows only")
def test_provider_configuration_survives_denied_credential_manager(tmp_path):
    app=create_app(tmp_path,8765,"credential-nonce")
    app.state.generation.vault=WindowsCredentialVault(
        tmp_path/"credentials",primary=DeniedCredentialManager())
    with TestClient(app,base_url="http://127.0.0.1:8765") as client:
        session=client.post("/api/v1/session",json={"bootstrap_nonce":"credential-nonce"}).json()
        headers={"Authorization":"Bearer "+session["token"],"Origin":"http://127.0.0.1:8765"}
        result=client.put("/api/v1/providers/openai",headers=headers,json={
            "model_id":"user-image-model","api_key":"local-test-key"})
        assert result.status_code==200,result.text
        assert result.json()["configured"] is True
        assert client.get("/api/v1/providers",headers=headers).json()[0]["model_id"]=="user-image-model"
        encrypted=list((tmp_path/"credentials").glob("*.dpapi"))
        assert len(encrypted)==1
        assert b"local-test-key" not in encrypted[0].read_bytes()
        assert b"local-test-key" not in (tmp_path/"montage.sqlite3").read_bytes()
        assert WindowsCredentialVault(tmp_path/"credentials",DeniedCredentialManager()).get_password(
            "Montage AI","openai")=="local-test-key"
