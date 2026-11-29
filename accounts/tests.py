from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import User


class EmailLoginTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.password = 'Test-password-23!'
        self.user = User.objects.create_user(
            email='operator@example.com',
            password=self.password,
        )

    def test_user_authenticates_with_email(self):
        response = self.client.post(
            reverse('accounts:login'),
            {'username': self.user.email, 'password': self.password},
        )

        self.assertRedirects(response, reverse('organizations:dashboard'))

    def test_invalid_password_does_not_authenticate(self):
        response = self.client.post(
            reverse('accounts:login'),
            {'username': self.user.email, 'password': 'wrong-password'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)


@override_settings(LOGIN_FAILURE_LIMIT=3)
class LoginThrottleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.password = 'Test-password-23!'
        self.user = User.objects.create_user(
            email='operator@example.com',
            password=self.password,
        )

    def post_login(self, password, email=None):
        return self.client.post(
            reverse('accounts:login'),
            {'username': email or self.user.email, 'password': password},
        )

    def test_blocks_correct_password_after_repeated_failures(self):
        for _ in range(3):
            self.post_login('wrong-password')

        response = self.post_login(self.password)

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertContains(response, 'Muitas tentativas de acesso')

    def test_limit_is_case_insensitive_per_email(self):
        for _ in range(3):
            self.post_login('wrong-password', email='OPERATOR@example.com')

        response = self.post_login(self.password)

        self.assertContains(response, 'Muitas tentativas de acesso')

    def test_success_resets_failure_count(self):
        for _ in range(2):
            self.post_login('wrong-password')
        self.assertRedirects(self.post_login(self.password), reverse('organizations:dashboard'))
        self.client.logout()

        for _ in range(2):
            self.post_login('wrong-password')
        response = self.post_login(self.password)

        self.assertRedirects(response, reverse('organizations:dashboard'))

    def test_missing_password_does_not_reset_failure_count(self):
        for _ in range(2):
            self.post_login('wrong-password')
        self.post_login('')
        self.post_login('wrong-password')

        response = self.post_login(self.password)

        self.assertContains(response, 'Muitas tentativas de acesso')
