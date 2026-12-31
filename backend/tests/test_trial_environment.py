import os
from pathlib import Path
import unittest
from unittest.mock import patch

from iac_studio.web import create_web_app


class TrialTest(unittest.TestCase):
    def test_trial_fails_closed(self):
        settings = dict(IAC_ENVIRONMENT='trial', IAC_AUTH_PROVIDER='cognito',
                        IAC_MANAGED_POSTGRES='1', IAC_CONVERSATION_DATABASE_URL='postgresql://local/test',
                        IAC_ENGINE_MODE='http', IAC_ENGINE_TOKEN='private')
        for key, value, error in [
            ('IAC_AUTH_PROVIDER', 'disabled', 'Trial'),
            ('IAC_ENGINE_TOKEN', '', 'Trial'),
            ('IAC_MANAGED_POSTGRES', '0', 'Trial'),
            ('IAC_CONVERSATION_DATABASE_URL', '', 'Trial'),
            ('IAC_LLM_PROVIDER', 'sagemaker', 'fixture'),
            ('IAC_INTAKE_LLM_PROVIDER', 'bedrock', 'fixture'),
            ('IAC_COGNITO_POOL_ID', '', 'POOL_ID'),
            ('IAC_ENVIRONMENT', 'production', 'SageMaker'),
            ('IAC_ENVIRONMENT', 'staging', 'SageMaker'),
        ]:
            with self.subTest(key=key), patch.dict(os.environ, {**settings, key: value}, clear=True):
                with self.assertRaisesRegex(ValueError, error):
                    create_web_app(Path('unused'), None, host='0.0.0.0', engine=object())

    def test_trial_uses_cognito_on_both_ports(self):
        settings = dict(IAC_ENVIRONMENT='trial', IAC_AUTH_PROVIDER='cognito',
                        IAC_COGNITO_POOL_ID='ap-southeast-1_abc', IAC_COGNITO_CLIENT_ID='client',
                        IAC_COGNITO_DOMAIN_PREFIX='trial-test', IAC_MANAGED_POSTGRES='1',
                        IAC_CONVERSATION_DATABASE_URL='postgresql://magi_app@db/trial',
                        IAC_ENGINE_MODE='http', IAC_ENGINE_TOKEN='private', IAC_ENGINE_URL='http://engine:8000')
        with patch.dict(os.environ, settings, clear=True), patch(
                'iac_studio.assistant.postgres.PostgresConversationRepository') as repository:
            app = create_web_app(Path('unused'), None, host='0.0.0.0')
            repository.assert_called_once_with(settings['IAC_CONVERSATION_DATABASE_URL'],
                                               initialize_schema=False, require_tls=True)
            self.assertIs(app.state.auth, app.state.admin.state.auth)
            self.assertEqual(app.state.auth.configuration()['provider'], 'cognito')
            self.assertIsNone(app.state.assistant.router.model)
