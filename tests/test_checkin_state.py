import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import httpx

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import checkin
from checkin import generate_balance_hash
from utils.config import AppConfig, ProviderConfig, load_accounts_config


def test_balance_hash_changes_when_quota_changes():
	before = {'account_1': {'quota': 100.0, 'used': 20.0}}
	after = {'account_1': {'quota': 125.0, 'used': 20.0}}

	assert generate_balance_hash(before) != generate_balance_hash(after)


def test_balance_hash_changes_when_used_quota_changes():
	before = {'account_1': {'quota': 100.0, 'used': 20.0}}
	after = {'account_1': {'quota': 100.0, 'used': 21.0}}

	assert generate_balance_hash(before) != generate_balance_hash(after)


def test_balance_hash_is_stable_for_equivalent_balances():
	left = {
		'account_2': {'quota': 50.0, 'used': 1.0},
		'account_1': {'quota': 100.0, 'used': 20.0},
	}
	right = {
		'account_1': {'used': 20.0, 'quota': 100.0},
		'account_2': {'used': 1.0, 'quota': 50.0},
	}

	assert generate_balance_hash(left) == generate_balance_hash(right)


async def test_anyrouter_access_token_checkin_uses_new_endpoint(monkeypatch):
	monkeypatch.setenv('ANYROUTER_ACCOUNTS', json.dumps([{'access_token': ' fixture-token ', 'api_user': '42'}]))
	accounts = load_accounts_config()
	assert accounts is not None
	requests = []

	def respond(request):
		requests.append((request.method, request.url.path))
		assert request.url.host == 'anyrouter.top'
		assert request.headers['Authorization'] == 'Bearer fixture-token'
		assert 'new-api-user' not in request.headers
		if request.method == 'POST':
			return httpx.Response(200, json={'success': True})
		return httpx.Response(200, json={'success': True, 'data': {'quota': 500000}})

	client = httpx.Client(transport=httpx.MockTransport(respond))
	monkeypatch.setattr(checkin.httpx, 'Client', lambda **kwargs: client)
	monkeypatch.setattr(checkin, 'prepare_cookies', AsyncMock(return_value={}))
	config = AppConfig(providers={'anyrouter': ProviderConfig(name='anyrouter', domain='https://anyrouter.top')})

	success, before, after = await checkin.check_in_account(accounts[0], 0, config)

	assert success and before and after
	assert requests == [('GET', '/api/user/self'), ('POST', '/api/user/checkin'), ('GET', '/api/user/self')]


async def test_anyrouter_access_token_cannot_be_sent_to_custom_origin(monkeypatch):
	monkeypatch.setenv('ANYROUTER_ACCOUNTS', json.dumps([{'access_token': 'fixture-token'}]))
	accounts = load_accounts_config()
	assert accounts is not None
	prepare_cookies = AsyncMock()
	monkeypatch.setattr(checkin, 'prepare_cookies', prepare_cookies)
	config = AppConfig(providers={'anyrouter': ProviderConfig(name='anyrouter', domain='https://example.com')})

	assert await checkin.check_in_account(accounts[0], 0, config) == (False, None, None)
	prepare_cookies.assert_not_awaited()
