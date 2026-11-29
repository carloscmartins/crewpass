from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from credentials.services import issue_credential
from organizations.models import Organization, OrganizationMembership
from staff.models import EventAssignment, StaffMember, StaffRole, TeamCategory

from .models import Event


class EventManagementTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='admin@example.com', password='secret-123')
        self.organization = Organization.objects.create(name='Organização A')
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.user,
            role=OrganizationMembership.Role.ADMIN,
        )
        self.client.force_login(self.user)

    def event_data(self, **overrides):
        return {
            'name': 'Festival Crew',
            'description': 'Evento de teste',
            'location': 'São Paulo',
            'starts_at': '2026-12-10T18:00',
            'ends_at': '2026-12-11T02:00',
            'status': Event.Status.PLANNING,
            **overrides,
        }

    def test_manager_can_create_event(self):
        response = self.client.post(
            reverse('events:create', args=[self.organization.slug]),
            self.event_data(status=Event.Status.FINISHED),
        )

        self.assertEqual(response.status_code, 302)
        event = Event.objects.get(name='Festival Crew')
        self.assertEqual(event.organization, self.organization)
        self.assertEqual(event.ends_at.day, 11)
        self.assertEqual(event.status, Event.Status.PLANNING)

    def test_editing_event_data_does_not_change_status(self):
        event = Event.objects.create(
            organization=self.organization,
            name='Evento ativo',
            location='Recife',
            starts_at='2026-12-10T18:00:00-03:00',
            ends_at='2026-12-11T02:00:00-03:00',
            status=Event.Status.ACTIVE,
        )

        self.client.post(
            reverse('events:edit', args=[self.organization.slug, event.pk]),
            self.event_data(status=Event.Status.CANCELLED),
        )

        event.refresh_from_db()
        self.assertEqual(event.name, 'Festival Crew')
        self.assertEqual(event.status, Event.Status.ACTIVE)

    def test_status_actions_require_confirmation_and_valid_transition(self):
        event = Event.objects.create(
            organization=self.organization,
            name='Evento em preparação',
            location='Recife',
            starts_at='2026-12-10T18:00:00-03:00',
            ends_at='2026-12-11T02:00:00-03:00',
        )
        activate_url = reverse('events:status', args=[self.organization.slug, event.pk, 'activate'])
        finish_url = reverse('events:status', args=[self.organization.slug, event.pk, 'finish'])

        confirmation = self.client.get(activate_url)
        event.refresh_from_db()
        self.assertContains(confirmation, 'Ativar evento')
        self.assertEqual(event.status, Event.Status.PLANNING)

        self.client.get(finish_url)
        self.client.post(finish_url)
        event.refresh_from_db()
        self.assertEqual(event.status, Event.Status.PLANNING)

        self.client.post(activate_url)
        event.refresh_from_db()
        self.assertEqual(event.status, Event.Status.ACTIVE)

        self.client.post(finish_url)
        event.refresh_from_db()
        self.assertEqual(event.status, Event.Status.FINISHED)

        self.client.post(reverse('events:status', args=[self.organization.slug, event.pk, 'reopen']))
        event.refresh_from_db()
        self.assertEqual(event.status, Event.Status.ACTIVE)

        unknown = self.client.post(reverse('events:status', args=[self.organization.slug, event.pk, 'delete']))
        self.assertEqual(unknown.status_code, 404)

    def test_operator_cannot_change_event_status(self):
        operator = User.objects.create_user(email='operator@example.com', password='secret-123')
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=operator,
            role=OrganizationMembership.Role.OPERATOR,
        )
        event = Event.objects.create(
            organization=self.organization,
            name='Evento protegido',
            location='Recife',
            starts_at='2026-12-10T18:00:00-03:00',
            ends_at='2026-12-11T02:00:00-03:00',
        )
        self.client.force_login(operator)

        response = self.client.post(
            reverse('events:status', args=[self.organization.slug, event.pk, 'activate'])
        )

        self.assertEqual(response.status_code, 403)
        event.refresh_from_db()
        self.assertEqual(event.status, Event.Status.PLANNING)

    def test_event_rejects_end_before_start(self):
        response = self.client.post(
            reverse('events:create', args=[self.organization.slug]),
            self.event_data(ends_at='2026-12-10T17:00'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Event.objects.exists())
        self.assertContains(response, 'O término deve ser posterior ao início.')

    def test_event_list_search_and_status_filter(self):
        Event.objects.create(
            organization=self.organization,
            name='Festival Crew',
            location='São Paulo',
            starts_at='2026-12-10T18:00:00-03:00',
            ends_at='2026-12-11T02:00:00-03:00',
            status=Event.Status.ACTIVE,
        )
        Event.objects.create(
            organization=self.organization,
            name='Feira Técnica',
            location='Campinas',
            starts_at='2026-12-12T18:00:00-03:00',
            ends_at='2026-12-12T23:00:00-03:00',
            status=Event.Status.PLANNING,
        )

        response = self.client.get(
            reverse('events:list', args=[self.organization.slug]),
            {'q': 'Festival', 'status': Event.Status.ACTIVE},
        )

        self.assertContains(response, 'Festival Crew')
        self.assertNotContains(response, 'Feira Técnica')

    def test_other_organization_event_is_not_visible(self):
        other_organization = Organization.objects.create(name='Organização B')
        event = Event.objects.create(
            organization=other_organization,
            name='Evento privado',
            location='Recife',
            starts_at='2026-12-10T18:00:00-03:00',
            ends_at='2026-12-11T02:00:00-03:00',
        )

        response = self.client.get(
            reverse('events:detail', args=[self.organization.slug, event.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_event_detail_links_to_credential_management(self):
        event = Event.objects.create(
            organization=self.organization,
            name='Evento com credenciamento',
            location='Curitiba',
            starts_at='2026-12-10T18:00:00-03:00',
            ends_at='2026-12-11T02:00:00-03:00',
        )

        response = self.client.get(
            reverse('events:detail', args=[self.organization.slug, event.pk])
        )

        team_url = reverse('credentials:list', args=[self.organization.slug, event.pk])
        self.assertRedirects(response, team_url)
        team = self.client.get(team_url)
        self.assertContains(team, reverse('staff:event_team_add', args=[self.organization.slug, event.pk]))
        self.assertContains(team, 'Ative para abrir a portaria')
        self.assertContains(team, reverse('events:status', args=[self.organization.slug, event.pk, 'activate']))
        self.assertEqual(team.context['team_count'], 0)
        self.assertEqual(team.context['ready_count'], 0)

    def test_event_detail_shows_assignment_and_credential_progress(self):
        event = Event.objects.create(
            organization=self.organization,
            name='Evento em operação',
            location='Curitiba',
            starts_at='2026-12-10T18:00:00-03:00',
            ends_at='2026-12-11T02:00:00-03:00',
            status=Event.Status.ACTIVE,
        )
        category = TeamCategory.objects.create(
            organization=self.organization,
            name='Produção',
        )
        role = StaffRole.objects.create(
            organization=self.organization,
            team_category=None,
            name='Técnico',
        )
        person = StaffMember.objects.create(
            organization=self.organization,
            full_name='Profissional de teste',
        )
        person.team_category = category
        person.staff_role = role
        person.save(update_fields=['team_category', 'staff_role', 'updated_at'])
        assignment = EventAssignment.objects.create(
            organization=self.organization,
            event=event,
            staff_member=person,
        )
        issue_credential(assignment, actor=self.user)

        response = self.client.get(
            reverse('events:detail', args=[self.organization.slug, event.pk]), follow=True,
        )

        self.assertEqual(response.context['team_count'], 1)
        self.assertEqual(response.context['ready_count'], 1)
        self.assertContains(response, '1 na equipe · 1 com pulseira ativa')
        self.assertContains(
            response,
            reverse('access_control:operation', args=[self.organization.slug, event.pk]),
        )
