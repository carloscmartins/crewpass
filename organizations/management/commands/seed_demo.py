from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from datetime import timedelta

from django.contrib.auth import get_user_model
from organizations.models import Organization, OrganizationMembership
from events.models import Event
from access_control.services import grant_event_operator
from credentials.services import issue_credential
from staff.models import Company, EventAssignment, Shift, StaffMember, StaffRole, TeamCategory

User = get_user_model()

class Command(BaseCommand):
    help = 'Cria dados de demonstração básicos.'

    def add_arguments(self, parser):
        parser.add_argument('--portaria', action='store_true', help='Prepara o cenário de teste local da portaria.')

    @transaction.atomic
    def handle(self, *args, **options):
        if options['portaria'] and not settings.DEBUG:
            raise CommandError('Use o cenário da portaria no ambiente local com DJANGO_DEBUG=true.')
        org, _ = Organization.objects.get_or_create(name='Organização Demo', defaults={'is_active': True})
        user, created = User.objects.get_or_create(email='demo@crewpass.local', defaults={'first_name': 'Demo', 'last_name': 'User', 'is_staff': True, 'is_active': True})
        if created:
            user.set_password('demo12345')
            user.save()
        OrganizationMembership.objects.get_or_create(organization=org, user=user, defaults={'role': OrganizationMembership.Role.ADMIN, 'is_active': True})
        now = timezone.now()
        event, _ = Event.objects.get_or_create(organization=org, name='Evento Demo', defaults={
            'location': 'Local Demo',
            'starts_at': now if options['portaria'] else now + timedelta(days=1),
            'ends_at': now + timedelta(days=2),
            'status': Event.Status.ACTIVE,
        })
        if options['portaria']:
            self.seed_gate(org, event, user)
        self.stdout.write(self.style.SUCCESS('Dados demo disponíveis.'))

    def seed_gate(self, org, event, manager):
        operator, created = User.objects.get_or_create(
            email='portaria@crewpass.local', defaults={'first_name': 'Portaria'},
        )
        if created:
            operator.set_password('demo12345')
            operator.save(update_fields=['password'])
        membership, _ = OrganizationMembership.objects.get_or_create(
            organization=org, user=operator, defaults={'role': OrganizationMembership.Role.OPERATOR},
        )
        if not membership.event_operator_grants.filter(event=event).exists():
            grant_event_operator(event, membership, manager)

        company, _ = Company.objects.get_or_create(organization=org, legal_name='Produção Aurora Demo')
        category, _ = TeamCategory.objects.get_or_create(organization=org, name='Montagem')
        role, _ = StaffRole.objects.get_or_create(organization=org, team_category=category, name='Assistente')
        Shift.objects.get_or_create(
            organization=org, name='Diurno', defaults={'starts_at': '08:00', 'ends_at': '16:00'},
        )
        for name in ('Ana Demo', 'Bruno Demo', 'Clara Demo'):
            person, _ = StaffMember.objects.get_or_create(
                organization=org, full_name=name,
                defaults={'company': company, 'team_category': category, 'staff_role': role},
            )
            if name == 'Clara Demo':
                continue
            assignment, _ = EventAssignment.objects.get_or_create(
                event=event, staff_member=person, defaults={'organization': org, 'company': company},
            )
            if name == 'Ana Demo' and not assignment.credentials.exists():
                issue_credential(assignment, actor=manager)
