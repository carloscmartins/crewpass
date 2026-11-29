from django import template
from django.urls import reverse

from access_control.models import EventOperatorGrant
from credentials.models import Credential
from events.models import Event
from events.status import available_actions, TRANSITIONS
from staff.models import EventAssignment

register = template.Library()


@register.inclusion_tag('components/event_steps.html')
def event_steps(event, organization):
    """Preparation checklist shown on every event page for managers."""
    slug = organization.slug
    team = EventAssignment.objects.filter(
        organization=organization,
        event=event,
        status=EventAssignment.Status.ACTIVE,
        staff_member__is_active=True,
    )
    team_count = team.count()
    ready_count = team.filter(credentials__status=Credential.Status.ACTIVE).distinct().count()
    operator_count = EventOperatorGrant.objects.filter(
        event=event,
        is_active=True,
        membership__is_active=True,
    ).count()
    is_active = event.status == Event.Status.ACTIVE

    team_url = reverse('credentials:list', args=[slug, event.pk])
    steps = [
        {
            'label': 'Equipe',
            'detail': f'{team_count} pessoa{"" if team_count == 1 else "s"}' if team_count else 'Adicione as pessoas',
            'done': team_count > 0,
            'url': team_url if team_count else reverse('staff:event_team_add', args=[slug, event.pk]),
        },
        {
            'label': 'Pulseiras',
            'detail': f'{ready_count} de {team_count} emitidas' if team_count else 'Depois da equipe',
            'done': team_count > 0 and ready_count == team_count,
            'url': team_url,
        },
        {
            'label': 'Operadores',
            'detail': (
                f'{operator_count} autorizado{"" if operator_count == 1 else "s"}'
                if operator_count
                else 'Opcional: gestores também operam'
            ),
            'done': operator_count > 0,
            'optional': True,
            'url': reverse('access_control:operator_management', args=[slug, event.pk]),
        },
        {
            'label': 'Portaria',
            'detail': 'Evento ativo' if is_active else 'Ative para abrir a portaria',
            'done': is_active,
            'url': (
                reverse('access_control:operation', args=[slug, event.pk])
                if is_active
                else reverse('events:status', args=[slug, event.pk, 'activate'])
            ),
        },
    ]
    current = next((step for step in steps if not step['done'] and not step.get('optional')), None)
    for step in steps:
        step['state'] = 'done' if step['done'] else ('current' if step is current else 'todo')

    actions = [
        {
            'key': key,
            'label': TRANSITIONS[key].title,
            'url': reverse('events:status', args=[slug, event.pk, key]),
            'danger': TRANSITIONS[key].danger,
        }
        for key in available_actions(event)
    ]
    return {
        'event': event,
        'organization': organization,
        'steps': steps,
        'show_steps': event.status == Event.Status.PLANNING or (is_active and current is not None),
        'actions': actions,
        'edit_url': reverse('events:edit', args=[slug, event.pk]),
    }
