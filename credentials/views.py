from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from events.models import Event
from organizations.access import get_membership, require_manager
from staff.models import EventAssignment

from .forms import ConfirmCredentialActionForm
from .models import Credential
from .qr import qr_svg_data
from .services import cancel_credential, issue_credential, replace_credential


def _get_event(membership, event_id):
    return get_object_or_404(
        Event,
        organization=membership.organization,
        pk=event_id,
    )


READ_ONLY_MESSAGE = (
    'O evento não está em preparação ou operação; as credenciais estão somente para consulta.'
)


def _get_credential(membership, event, credential_id):
    return get_object_or_404(
        Credential.objects.select_related(
            'event_assignment__staff_member',
            'event_assignment__event',
            'event_assignment__company',
            'event_assignment__staff_member__team_category',
            'event_assignment__staff_member__staff_role',
            'replaced_by',
        ),
        event_assignment__organization=membership.organization,
        event_assignment__event=event,
        pk=credential_id,
    )


def _credential_history_entry(credential):
    """Summarize who issued and closed a credential, from its audit trail."""
    entries = list(credential.audit_entries.all())
    issued = next((entry for entry in entries if entry.action == 'ISSUED'), None)
    closed = next((entry for entry in entries if entry.action in ('CANCELLED', 'REPLACED')), None)
    return {
        'credential': credential,
        'issued_by': issued.actor.get_short_name() if issued else '',
        'closed_at': closed.created_at if closed else credential.cancelled_at,
        'closed_by': closed.actor.get_short_name() if closed else '',
    }


@login_required
def credential_list(request, org_slug, event_id):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    event = _get_event(membership, event_id)
    assignments = EventAssignment.objects.filter(
        organization=membership.organization,
        event=event,
    ).select_related(
        'staff_member', 'company', 'staff_member__team_category', 'staff_member__staff_role'
    ).prefetch_related('scheduled_shifts__shift')
    active_team = assignments.filter(status=EventAssignment.Status.ACTIVE, staff_member__is_active=True)
    team_count = active_team.count()
    ready_count = active_team.filter(credentials__status=Credential.Status.ACTIVE).count()
    query = request.GET.get('q', '').strip()
    if query:
        assignments = assignments.filter(
            Q(staff_member__full_name__icontains=query)
            | Q(company__legal_name__icontains=query)
            | Q(company__trade_name__icontains=query)
        )

    assignment_ids = list(assignments.values_list('pk', flat=True))
    credentials = Credential.objects.filter(
        event_assignment_id__in=assignment_ids,
    ).prefetch_related('audit_entries__actor').order_by('issued_at', 'pk')
    latest_by_assignment = {}
    active_by_assignment = {}
    history_by_assignment = {}
    for credential in credentials:
        latest_by_assignment[credential.event_assignment_id] = credential
        if credential.status == Credential.Status.ACTIVE:
            active_by_assignment[credential.event_assignment_id] = credential
        history_by_assignment.setdefault(credential.event_assignment_id, []).append(
            _credential_history_entry(credential)
        )

    rows = [
        {
            'assignment': assignment,
            'credential': active_by_assignment.get(assignment.pk)
            or latest_by_assignment.get(assignment.pk),
            'active_credential': active_by_assignment.get(assignment.pk),
            'eligible': (
                assignment.status == EventAssignment.Status.ACTIVE
                and assignment.staff_member.is_active
                and event.is_editable
            ),
            'shift': next(iter(assignment.scheduled_shifts.all()), None),
            'history': list(reversed(history_by_assignment.get(assignment.pk, []))),
        }
        for assignment in assignments
    ]
    return render(
        request,
        'credentials/credential_list.html',
        {
            'organization': membership.organization,
            'membership': membership,
            'event': event,
            'rows': rows,
            'team_count': team_count,
            'ready_count': ready_count,
            'query': query,
        },
    )


@login_required
def credential_issue(request, org_slug, event_id, assignment_id):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    event = _get_event(membership, event_id)
    assignment = get_object_or_404(
        EventAssignment.objects.select_related('staff_member', 'event'),
        organization=membership.organization,
        event=event,
        pk=assignment_id,
    )
    if not event.is_editable:
        messages.error(request, READ_ONLY_MESSAGE)
        return redirect('credentials:list', org_slug=org_slug, event_id=event.pk)
    existing = Credential.objects.filter(
        event_assignment=assignment,
        status=Credential.Status.ACTIVE,
    ).first()
    if existing:
        messages.info(request, 'Esta participação já possui uma credencial ativa.')
        return redirect(
            'credentials:list',
            org_slug=org_slug,
            event_id=event.pk,
        )

    form = ConfirmCredentialActionForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        try:
            issue_credential(assignment, actor=request.user)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, 'Credencial emitida com sucesso.')
            return redirect(
                'credentials:list',
                org_slug=org_slug,
                event_id=event.pk,
            )

    return render(
        request,
        'credentials/confirm_action.html',
        {
            'organization': membership.organization,
            'membership': membership,
            'event': event,
            'assignment': assignment,
            'credential': None,
            'form': form,
            'action_title': 'Emitir pulseira',
            'action_description': 'Será criado um QR Code exclusivo para esta pessoa neste evento.',
            'action_points': [
                'O QR contém somente um código aleatório, sem nome, CPF ou telefone.',
                'Depois de emitir, use “Imprimir” para gerar a pulseira.',
                'Fica registrado quem emitiu e quando.',
            ],
            'submit_label': 'Emitir pulseira',
            'cancel_url': reverse('credentials:list', args=[org_slug, event.pk]),
        },
    )


@login_required
def credential_action(request, org_slug, event_id, credential_id, action):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    event = _get_event(membership, event_id)
    if action not in ('cancel', 'replace'):
        raise Http404

    credential = _get_credential(membership, event, credential_id)
    if not event.is_editable:
        messages.error(request, READ_ONLY_MESSAGE)
        return redirect('credentials:list', org_slug=org_slug, event_id=event.pk)
    if credential.status != Credential.Status.ACTIVE:
        messages.error(request, 'A credencial selecionada não está ativa.')
        return redirect('credentials:list', org_slug=org_slug, event_id=event.pk)

    form = ConfirmCredentialActionForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        try:
            if action == 'cancel':
                cancel_credential(credential, actor=request.user)
                messages.success(
                    request,
                    'Credencial cancelada. O código anterior não pode ser reutilizado.',
                )
            else:
                replace_credential(credential, actor=request.user)
                messages.success(
                    request,
                    'Credencial substituída; a nova credencial já está ativa.',
                )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            return redirect('credentials:list', org_slug=org_slug, event_id=event.pk)

    return render(
        request,
        'credentials/confirm_action.html',
        {
            'organization': membership.organization,
            'membership': membership,
            'event': event,
            'assignment': credential.event_assignment,
            'credential': credential,
            'form': form,
            'action_title': (
                'Cancelar pulseira' if action == 'cancel' else 'Substituir pulseira'
            ),
            'action_description': (
                'Use quando a pulseira não deve mais dar acesso, por exemplo se a pessoa saiu da equipe.'
                if action == 'cancel'
                else 'Use quando a pulseira foi perdida, danificada ou trocada. Nada é apagado:'
            ),
            'action_points': (
                [
                    'A pessoa continua no cadastro e na equipe do evento.',
                    'O QR atual deixa de funcionar e não pode ser reaproveitado.',
                    'O histórico de entradas e saídas é mantido; uma nova pulseira pode ser emitida depois.',
                    'Fica registrado quem cancelou e quando.',
                ]
                if action == 'cancel'
                else [
                    'A pessoa continua no cadastro e na equipe do evento; o cadastro não fica bloqueado.',
                    'Uma nova pulseira é emitida na hora e o QR anterior deixa de funcionar.',
                    'O histórico de entradas e saídas é mantido e a próxima ação sugerida na portaria continua a mesma.',
                    'Fica registrado quem fez a troca e quando, no histórico de pulseiras da pessoa.',
                ]
            ),
            'submit_label': (
                'Confirmar cancelamento' if action == 'cancel' else 'Confirmar substituição'
            ),
            'cancel_url': reverse('credentials:list', args=[org_slug, event.pk]),
        },
    )


@login_required
def credential_print(request, org_slug, event_id, credential_id):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    event = _get_event(membership, event_id)
    credential = _get_credential(membership, event, credential_id)
    if credential.status != Credential.Status.ACTIVE:
        messages.error(request, 'Somente credenciais ativas podem ser impressas.')
        return redirect('credentials:list', org_slug=org_slug, event_id=event.pk)
    if (
        credential.event_assignment.status != EventAssignment.Status.ACTIVE
        or event.status == Event.Status.CANCELLED
    ):
        messages.error(
            request,
            'A participação ou o evento está cancelado; '
            'não é possível imprimir a credencial.',
        )
        return redirect('credentials:list', org_slug=org_slug, event_id=event.pk)

    return render(
        request,
        'credentials/credential_print.html',
        {
            'organization': membership.organization,
            'event': event,
            'credential': credential,
            'qr_image': qr_svg_data(credential.code),
        },
    )
