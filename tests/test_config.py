import os

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.engine import ReplayEngine, make_engine
from app.extract import NullExtractor, make_extractor

# R92: lo que un desarrollador podría tener exportado en su shell, con la llave falsa. Una minúscula también cuenta:
# pydantic-settings no distingue mayúsculas en los nombres.
EXPORTED = {"MAX_DAILY_USD": "99", "ENGINE_MODE": "live", "max_experiment_usd": "99", "SECRET_KEY": "k" * 40,
            "ADMIN_PASSWORD": "pw-exported", "CONTACT_EMAIL": "ops@example.org",
            "ANTHROPIC_API_KEY": "sk-fake-exported-key"}

def test_defaults_are_safe():
    s = Settings(_env_file=None)
    assert s.engine_mode == "replay"
    assert s.product_name == "Answershed"
    assert (s.max_tokens, s.max_uses, s.search_tool_version) == (4096, 5, "web_search_20260318")
    assert (s.n_b0, s.n_sb, s.n_arm) == (200, 20, 100)
    assert (s.max_daily_usd, s.max_experiment_usd) == (40.0, 40.0)

def test_prod_requires_real_secrets():
    with pytest.raises(ValueError):
        Settings(_env_file=None, environment="prod")
    Settings(_env_file=None, environment="prod", secret_key="x" * 32, admin_password="pw", contact_email="a@b.mx")

def test_prod_requires_contact_email():
    prod = dict(_env_file=None, environment="prod", secret_key="x" * 32, admin_password="pw")
    with pytest.raises(ValidationError, match="contact_email is required in prod"):
        Settings(**prod)
    with pytest.raises(ValidationError, match="contact_email is required in prod"):
        Settings(**prod, contact_email="   ")
    Settings(_env_file=None, contact_email="")  # en desarrollo puede faltar

def test_prod_requires_a_long_altcha_key_when_one_is_set():
    """ALTCHA_HMAC_KEY vacía se deriva de SECRET_KEY; si se pone, en producción tiene la misma regla de largo: con
    una llave corta, quien la adivine firma sus propios retos y el captcha deja de servir."""
    prod = dict(_env_file=None, environment="prod", secret_key="x" * 32, admin_password="pw", contact_email="a@b.mx")
    Settings(**prod)  # vacía: se deriva
    Settings(**prod, altcha_hmac_key="k" * 32)
    for short in ("short", "k" * 31):
        with pytest.raises(ValidationError, match="altcha_hmac_key must be empty") as err:
            Settings(**prod, altcha_hmac_key=short)
        assert short not in str(err.value)  # el error no repite la llave
    Settings(_env_file=None, altcha_hmac_key="short")  # en desarrollo vale cualquiera

@pytest.mark.parametrize(("values", "message", "watched"), (
    ({"secret_key": "x" * 21 + "TAIL-OF-KEY"}, "admin_password is required in prod", "TAIL-OF-KEY"),
    ({"anthropic_api_key": "sk-fake-TAIL-OF-API-KEY"}, "secret_key must be at least 32 characters", "TAIL-OF-API-KEY"),
    ({"secret_key": "short-key"}, "secret_key must be at least 32 characters", "short-key"),
    ({"admin_password": "pw-fake"}, "secret_key must be at least 32 characters", "pw-fake"),
), ids=("secret-key", "api-key", "short-key", "admin-password"))
def test_failed_validation_does_not_echo_the_values(values, message, watched):
    """El texto del error acaba en los registros del contenedor: no debe llevar los valores recibidos.

    Pydantic abrevia el diccionario de entrada (deja ver su principio y su final, con las llaves en el orden de los
    campos), así que cada caso lleva un solo valor vigilado y ese valor cierra el diccionario: sin
    `hide_input_in_errors` el error lo repetiría y la prueba fallaría. La llave de la API va sola porque, junto a
    `secret_key`, quedaba en la parte oculta y la prueba pasaba con la opción o sin ella.
    """
    with pytest.raises(ValidationError) as err:
        Settings(_env_file=None, environment="prod", **values)
    assert message in str(err.value)
    assert watched not in str(err.value)


def test_every_test_starts_without_the_developers_settings():
    """La fixture autouse de conftest (R92): sin .env, sin variables con el nombre de un campo de Settings y sin el
    Settings que get_settings() guardó antes (app.worker lo llama al importarse). La falla da nombres, no valores."""
    assert Settings.model_config["env_file"] is None
    assert not [name for name in os.environ if name.lower() in Settings.model_fields]
    assert get_settings.cache_info().currsize == 0


def test_a_dotenv_in_the_working_directory_does_not_reach_the_tests(tmp_path, monkeypatch):
    """Settings lee .env desde el directorio de trabajo, y el README pide ENGINE_MODE=live y la llave en ese .env para
    el estudio (R92): ninguna prueba lo lee."""
    (tmp_path / ".env").write_text("ENGINE_MODE=live\nMAX_DAILY_USD=99\nANTHROPIC_API_KEY=sk-fake-dotenv-key\n",
                                   encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    for settings in (Settings(), get_settings()):
        assert (settings.engine_mode, settings.max_daily_usd) == ("replay", 40.0)
        no_key = settings.anthropic_api_key is None  # sin comparar el valor: una falla no imprime ninguna llave
        assert no_key


@pytest.fixture(scope="class")
def exported():
    """EXPORTED en el entorno mientras dura la clase. Una fixture de clase se arma antes que las de función, así que
    las variables llegan antes que la fixture de conftest, como las de un shell."""
    with pytest.MonkeyPatch.context() as mp:
        for name, value in EXPORTED.items():
            mp.setenv(name, value)
        yield


@pytest.mark.usefixtures("exported")
class TestWithTheDevelopersSettingsExported:
    """R92: con las variables del desarrollador exportadas, las pruebas de arriba pasan igual."""

    def test_the_defaults_still_hold(self):
        test_defaults_are_safe()

    def test_prod_still_requires_its_secrets(self):
        test_prod_requires_real_secrets()
        test_prod_requires_contact_email()

    def test_no_test_builds_a_live_engine_from_them(self):
        no_key = get_settings().anthropic_api_key is None
        assert no_key
        assert isinstance(make_engine(get_settings()), ReplayEngine)
        assert isinstance(make_extractor(get_settings()), NullExtractor)
