from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from access_control.models import Movement
from credentials.models import Credential
from organizations.access import get_membership, require_manager
from staff.models import EventAssignment

from .forms import EventForm
from .models import Event
from .status import TRANSITIONS, change_event_status


@login_required
def event_list(request, org_slug):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    active_team = Q(
        assignments__status=EventAssignment.Status.ACTIVE,
        assignments__staff_member__is_active=True,
    )
    events = Event.objects.filter(organization=membership.organization).annotate(
        team_count=Count('assignments', filter=active_team, distinct=True),
        ready_count=Count(
            'assignments',
            filter=active_team & Q(assignments__credentials__status=Credential.Status.ACTIVE),
            distinct=True,
        ),
    )
    query = request.GET.get('q', '').strip()
    selected_status = request.GET.get('status', '')
    if query:
        events = events.filter(Q(name__icontains=query) | Q(location__icontains=query))
    if selected_status in Event.Status.values:
        events = events.filter(status=selected_status)
    return render(
        request,
        'events/event_list.html',
        {
            'organization': membership.organization,
            'membership': membership,
            'events': events,
            'query': query,
            'selected_status': selected_status,
            'status_choices': Event.Status.choices,
        },
    )


@login_required
def event_detail(request, org_slug, pk):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    event = get_object_or_404(Event, organization=membership.organization, pk=pk)
    if event.status == Event.Status.FINISHED or (
        event.status == Event.Status.ACTIVE and Movement.objects.filter(event=event).exists()
    ):
        return redirect('reports:dashboard', org_slug=org_slug, event_id=event.pk)
    return redirect('credentials:list', org_slug=org_slug, event_id=event.pk)


@login_required
def event_create(request, org_slug):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    return _event_form(request, membership, None)


@login_required
def event_edit(request, org_slug, pk):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    event = get_object_or_404(Event, organization=membership.organization, pk=pk)
    return _event_form(request, membership, event)


@login_required
def event_status(request, org_slug, pk, action):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    event = get_object_or_404(Event, organization=membership.organization, pk=pk)
    transition = TRANSITIONS.get(action)
    if transition is None:
        raise Http404
    back_url = reverse('events:detail', args=[org_slug, event.pk])
    if event.status != transition.source:
        messages.error(
            request,
            f'Não é possível {transition.title.lower()}: o evento está {event.get_status_display().lower()}.',
        )
        return redirect(back_url)

    error = None
    if request.method == 'POST':
        try:
            change_event_status(event, action)
        except ValidationError as exc:
            error = ' '.join(exc.messages)
        else:
            messages.success(request, transition.success_message)
            return redirect(back_url)

    return render(
        request,
        'events/status_confirm.html',
        {
            'organization': membership.organization,
            'membership': membership,
            'event': event,
            'transition': transition,
            'error': error,
            'cancel_url': back_url,
        },
    )


def _event_form(request, membership, event):
    form = EventForm(request.POST if request.method == 'POST' else None, instance=event)
    if request.method == 'POST' and form.is_valid():
        event = form.save(commit=False)
        event.organization = membership.organization
        if not event.pk:
            event.status = Event.Status.PLANNING
        event.save()
        messages.success(request, 'Evento salvo com sucesso.')
        return redirect('events:detail', org_slug=membership.organization.slug, pk=event.pk)

    return render(
        request,
        'crud/form.html',
        {
            'organization': membership.organization,
            'membership': membership,
            'form': form,
            'page_title': 'Editar evento' if event else 'Novo evento',
            'page_description': (
                'Informe os dados e o período de realização. Todo evento novo começa em '
                'planejamento; ative-o quando a portaria for abrir.'
                if not event
                else 'Informe os dados e o período de realização.'
            ),
            'event': event,
            'cancel_url': reverse(
                'events:detail' if event else 'events:list',
                kwargs=(
                    {'org_slug': membership.organization.slug, 'pk': event.pk}
                    if event
                    else {'org_slug': membership.organization.slug}
                ),
            ),
        },
    )
