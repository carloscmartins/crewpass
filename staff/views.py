from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from events.models import Event
from organizations.access import get_membership, require_manager

from .forms import (
    CompanyForm,
    EventAssignmentEditForm,
    EventAssignmentForm,
    ShiftForm,
    StaffMemberForm,
    StaffRoleFormSet,
    TeamCategoryForm,
)
from .models import (
    Company,
    EventAssignment,
    EventAssignmentShift,
    Shift,
    StaffMember,
    StaffRole,
    TeamCategory,
)


READ_ONLY_MESSAGE = 'O evento não está em preparação ou operação; a equipe está somente para consulta.'


def _common_context(membership):
    return {
        'organization': membership.organization,
        'membership': membership,
        'can_manage': membership.role in ('ADMIN', 'SUPERVISOR'),
    }


def _save_form(
    request,
    membership,
    form_class,
    instance,
    *,
    title,
    description,
    cancel_url,
    success_url,
    initial=None,
    dependent_role_field=False,
    extra_context=None,
):
    form = form_class(
        request.POST if request.method == 'POST' else None,
        instance=instance,
        organization=membership.organization,
        initial=initial,
    )
    if request.method == 'POST' and form.is_valid():
        record = form.save(commit=False)
        record.organization = membership.organization
        record.save()
        messages.success(request, 'Cadastro salvo com sucesso.')
        return redirect(success_url)

    return render(
        request,
        'crud/form.html',
        {
            **_common_context(membership),
            'form': form,
            'page_title': title,
            'page_description': description,
            'cancel_url': cancel_url,
            'dependent_role_field': dependent_role_field,
            **(extra_context or {}),
        },
    )


@login_required
def company_list(request, org_slug):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    companies = Company.objects.filter(organization=membership.organization)
    query = request.GET.get('q', '').strip()
    active = request.GET.get('active', '')
    if query:
        companies = companies.filter(
            Q(legal_name__icontains=query)
            | Q(trade_name__icontains=query)
            | Q(contact_name__icontains=query)
        )
    if active in ('1', '0'):
        companies = companies.filter(is_active=(active == '1'))
    rows = [
        {
            'name': company.trade_name or company.legal_name,
            'subtitle': company.legal_name if company.trade_name else company.contact_name,
            'status': 'Ativa' if company.is_active else 'Inativa',
            'active': company.is_active,
            'edit_url': reverse('staff:company_edit', args=[org_slug, company.pk]),
        }
        for company in companies
    ]
    return _directory_response(
        request,
        membership,
        'Empresas',
        'Empresas prestadoras de serviços da organização.',
        rows,
        'staff:company_create',
        query,
        active,
        extra_context={'search_placeholder': 'Nome ou contato', 'create_label': 'Nova empresa'},
    )


@login_required
def company_create(request, org_slug):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    return _company_form(request, membership)


@login_required
def company_edit(request, org_slug, pk):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    company = get_object_or_404(Company, organization=membership.organization, pk=pk)
    return _company_form(request, membership, company)


def _company_form(request, membership, instance=None):
    organization = membership.organization
    return _save_form(
        request,
        membership,
        CompanyForm,
        instance,
        title='Editar empresa' if instance else 'Nova empresa',
        description='Cadastre os dados da empresa prestadora de serviços.',
        cancel_url=reverse('staff:company_list', args=[organization.slug]),
        success_url=reverse('staff:company_list', args=[organization.slug]),
    )


@login_required
def staff_list(request, org_slug):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    people = StaffMember.objects.filter(organization=membership.organization).select_related(
        'company', 'team_category', 'staff_role'
    )
    query = request.GET.get('q', '').strip()
    active = request.GET.get('active', '')
    if query:
        people = people.filter(
            Q(full_name__icontains=query)
            | Q(email__icontains=query)
            | Q(phone__icontains=query)
        )
    if active in ('1', '0'):
        people = people.filter(is_active=(active == '1'))
    rows = [
        {
            'name': person.full_name,
            'subtitle': ' · '.join(
                part for part in (
                    str(person.company) if person.company else '',
                    person.team_category.name if person.team_category else '',
                    person.staff_role.name if person.staff_role else '',
                ) if part
            ) or 'Sem empresa ou função definida',
            'status': 'Ativo' if person.is_active else 'Inativo',
            'active': person.is_active,
            'edit_url': reverse('staff:person_edit', args=[org_slug, person.pk]),
        }
        for person in people
    ]
    return _directory_response(
        request,
        membership,
        'Cadastro de pessoas',
        'Cadastro permanente de cada pessoa, reaproveitado em todos os eventos.',
        rows,
        'staff:person_create',
        query,
        active,
        extra_context={'search_placeholder': 'Nome, e-mail ou telefone', 'create_label': 'Nova pessoa'},
    )


@login_required
def staff_create(request, org_slug):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    return _person_form(request, membership)


@login_required
def staff_edit(request, org_slug, pk):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    person = get_object_or_404(StaffMember, organization=membership.organization, pk=pk)
    return _person_form(request, membership, person)


def _person_form(request, membership, instance=None):
    organization = membership.organization
    return _save_form(
        request,
        membership,
        StaffMemberForm,
        instance,
        title='Editar pessoa' if instance else 'Nova pessoa',
        description=(
            'Cadastro permanente, reaproveitado em todos os eventos. Use somente os dados '
            'necessários para a operação; o CPF é opcional. Empresa, categoria e função são '
            'usadas quando a pessoa entra na equipe de um evento.'
        ),
        cancel_url=reverse('staff:person_list', args=[organization.slug]),
        success_url=reverse('staff:person_list', args=[organization.slug]),
        dependent_role_field=True,
    )


@login_required
def category_list(request, org_slug):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    return _catalog_list(
        request,
        membership,
        TeamCategory,
        'Categorias e funções',
        'staff:category_create',
        'staff:category_edit',
    )


@login_required
def category_create(request, org_slug):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    return _category_form(request, membership)


@login_required
def category_edit(request, org_slug, pk):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    category = get_object_or_404(TeamCategory, organization=membership.organization, pk=pk)
    return _category_form(request, membership, category)


def _category_form(request, membership, instance=None):
    organization = membership.organization
    form = TeamCategoryForm(
        request.POST if request.method == 'POST' else None,
        instance=instance,
        organization=organization,
    )
    role_queryset = (
        StaffRole.objects.filter(organization=organization, team_category=instance)
        if instance
        else StaffRole.objects.none()
    )
    function_formset = StaffRoleFormSet(
        request.POST if request.method == 'POST' else None,
        instance=instance,
        queryset=role_queryset,
        prefix='functions',
        organization=organization,
    )

    if request.method == 'POST':
        form_is_valid = form.is_valid()
        formset_is_valid = function_formset.is_valid()
        if form_is_valid and formset_is_valid:
            selected_unlinked = list(form.cleaned_data.get('unlinked_roles', []))
            unlinked_names = {role.name.casefold() for role in selected_unlinked}
            inline_names = {
                child_form.cleaned_data.get('name', '').strip().casefold()
                for child_form in function_formset.forms
                if child_form.cleaned_data.get('name', '').strip()
            }
            if unlinked_names & inline_names:
                form.add_error(
                    'unlinked_roles',
                    'Uma função selecionada já existe nesta categoria. Revise a lista.',
                )
            else:
                try:
                    with transaction.atomic():
                        category = form.save(commit=False)
                        category.organization = organization
                        category.save()
                        function_formset.instance = category
                        function_formset.save()
                        for role in selected_unlinked:
                            role.team_category = category
                            role.save(update_fields=['team_category', 'updated_at'])
                except IntegrityError:
                    form.add_error(
                        None,
                        'Não foi possível salvar. Verifique se o grupo e as funções não estão duplicados.',
                    )
                else:
                    messages.success(request, 'Categoria e funções salvas com sucesso.')
                    return redirect(
                        'staff:category_edit',
                        org_slug=organization.slug,
                        pk=category.pk,
                    )

    return render(
        request,
        'crud/form.html',
        {
            **_common_context(membership),
            'form': form,
            'function_formset': function_formset,
            'page_title': 'Editar categoria e funções' if instance else 'Nova categoria e funções',
            'page_description': (
                'Cadastre a categoria e suas funções juntas. Cada função pertence a uma categoria; '
                'a mesma descrição pode ser cadastrada em outra categoria.'
            ),
            'cancel_url': reverse('staff:category_list', args=[organization.slug]),
        },
    )


def _catalog_list(request, membership, model, title, create_url_name, edit_url_name):
    items = model.objects.filter(organization=membership.organization)
    if model is TeamCategory:
        items = items.prefetch_related('staff_roles')
    query = request.GET.get('q', '').strip()
    active = request.GET.get('active', '')
    if query:
        items = items.filter(name__icontains=query)
    if active in ('1', '0'):
        items = items.filter(is_active=(active == '1'))
    rows = []
    for item in items:
        subtitle = ''
        if model is TeamCategory:
            function_count = len(item.staff_roles.all())
            subtitle = f'{function_count} função' + ('' if function_count == 1 else 's')
        rows.append({
            'name': item.name,
            'subtitle': subtitle,
            'status': 'Ativa' if item.is_active else 'Inativa',
            'active': item.is_active,
            'edit_url': reverse(edit_url_name, args=[membership.organization.slug, item.pk]),
            'edit_label': 'Editar categoria e funções' if model is TeamCategory else 'Editar',
        })
    return _directory_response(
        request,
        membership,
        title,
        'Cada categoria reúne suas funções e é reutilizada em todos os eventos.',
        rows,
        create_url_name,
        query,
        active,
        extra_context={'search_placeholder': 'Nome da categoria', 'create_label': 'Nova categoria'},
    )


def _catalog_form(request, membership, form_class, instance, singular, list_route, success_route):
    organization = membership.organization
    return _save_form(
        request,
        membership,
        form_class,
        instance,
        title=f'{"Editar" if instance else "Nova"} {singular.lower()}',
        description=f'Cadastre uma {singular.lower()} reutilizável nesta organização.',
        cancel_url=reverse(list_route, args=[organization.slug]),
        success_url=reverse(success_route, args=[organization.slug]),
    )


def _directory_response(
    request,
    membership,
    title,
    description,
    rows,
    create_url_name,
    query='',
    active='',
    extra_context=None,
):
    return render(
        request,
        'crud/directory_list.html',
        {
            **_common_context(membership),
            'page_title': title,
            'page_description': description,
            'rows': rows,
            'create_url': reverse(create_url_name, args=[membership.organization.slug]),
            'query': query,
            'active_filter': active,
            **(extra_context or {}),
        },
    )


def _org_event_or_none(organization, event_id):
    if not str(event_id).isdigit():
        return None
    return Event.objects.filter(organization=organization, pk=event_id).first()


@login_required
def assignment_list(request, org_slug):
    """Legacy organization-wide team list; the team now lives inside each event."""
    membership = get_membership(request, org_slug)
    require_manager(membership)
    event = _org_event_or_none(membership.organization, request.GET.get('event', ''))
    if event:
        return redirect('credentials:list', org_slug=org_slug, event_id=event.pk)
    return redirect('events:list', org_slug=org_slug)


@login_required
def assignment_create(request, org_slug):
    """Legacy entry point; people are added from the event team page."""
    membership = get_membership(request, org_slug)
    require_manager(membership)
    event = _org_event_or_none(membership.organization, request.GET.get('event', ''))
    if event:
        return redirect('staff:event_team_add', org_slug=org_slug, event_id=event.pk)
    return redirect('events:list', org_slug=org_slug)


@login_required
def event_team_add(request, org_slug, event_id):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    org = membership.organization
    event = get_object_or_404(Event, organization=org, pk=event_id)
    if not event.is_editable:
        messages.error(request, 'O evento não está em preparação ou operação; a equipe está somente para consulta.')
        return redirect('credentials:list', org_slug=org_slug, event_id=event.pk)
    people = StaffMember.objects.filter(organization=org, is_active=True).select_related('company')
    people = people.filter(Q(company__isnull=True) | Q(company__organization=org))
    query = request.GET.get('q', '').strip()
    if request.method == 'POST':
        try:
            person = forms.ModelChoiceField(queryset=people).clean(request.POST.get('person'))
        except forms.ValidationError as error:
            raise Http404 from error
        assignment, created = EventAssignment.objects.get_or_create(
            event=event, staff_member=person, organization=org, defaults={'company': person.company},
        )
        if created:
            messages.success(request, f'{person.full_name} agora faz parte da equipe de {event.name}.')
        else:
            messages.info(request, 'Esta pessoa já tem uma participação neste evento.')
        return redirect(reverse('credentials:list', args=[org_slug, event.pk], fragment=f'person-{assignment.pk}'))
    matches = list(people.filter(full_name__icontains=query).order_by('full_name', 'pk')[:31]) if query else []
    enrolled = set(event.assignments.filter(organization=org, staff_member__in=matches).values_list('staff_member_id', flat=True))
    return render(request, 'staff/event_team_add.html', {
        **_common_context(membership), 'event': event, 'query': query, 'people': matches[:30],
        'enrolled': enrolled, 'has_more': len(matches) > 30,
    })


@login_required
def assignment_person_create(request, org_slug, event_id):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    event = get_object_or_404(Event, organization=membership.organization, pk=event_id)
    if not event.is_editable:
        messages.error(request, 'O evento não está em preparação ou operação; a equipe está somente para consulta.')
        return redirect('credentials:list', org_slug=org_slug, event_id=event.pk)
    person_form = StaffMemberForm(
        request.POST if request.method == 'POST' else None,
        organization=membership.organization,
        prefix='person',
        initial={'full_name': request.GET.get('name', '')[:180]},
    )
    assignment_form = EventAssignmentForm(
        request.POST if request.method == 'POST' else None,
        organization=membership.organization,
        include_event_staff=False,
        prefix='assignment',
    )
    if request.method == 'POST' and person_form.is_valid() and assignment_form.is_valid():
        try:
            with transaction.atomic():
                person = person_form.save(commit=False)
                person.organization = membership.organization
                person.save()
                assignment = assignment_form.save(commit=False)
                assignment.organization = membership.organization
                assignment.event = event
                assignment.staff_member = person
                assignment.company = person.company
                assignment.status = EventAssignment.Status.ACTIVE
                assignment.save()
                shift_selected = assignment_form.cleaned_data['shift']
                if shift_selected:
                    EventAssignmentShift.objects.create(
                        event_assignment=assignment,
                        shift=shift_selected,
                        created_by=request.user,
                    )
        except IntegrityError:
            assignment_form.add_error(
                None,
                'Não foi possível associar o profissional. Confira se ele já participa deste evento.',
            )
        else:
            messages.success(
                request,
                f'{person.full_name} agora faz parte da equipe de {event.name}.',
            )
            return redirect(
                reverse('credentials:list', args=[org_slug, event.pk], fragment=f'person-{assignment.pk}')
            )

    return render(
        request,
        'staff/event_staff_registration.html',
        {
            **_common_context(membership),
            'event': event,
            'person_form': person_form,
            'assignment_form': assignment_form,
            'cancel_url': reverse(
                'credentials:list',
                args=[membership.organization.slug, event.pk],
            ),
        },
    )


@login_required
def assignment_edit(request, org_slug, pk):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    organization = membership.organization
    assignment = get_object_or_404(
        EventAssignment.objects.select_related('event', 'staff_member'),
        organization=organization,
        event__organization=organization,
        pk=pk,
    )
    event = assignment.event
    team_url = reverse('credentials:list', args=[org_slug, event.pk], fragment=f'person-{assignment.pk}')
    if not event.is_editable:
        messages.error(request, READ_ONLY_MESSAGE)
        return redirect(team_url)

    current_shift = assignment.scheduled_shifts.select_related('shift').first()
    form = EventAssignmentEditForm(
        request.POST if request.method == 'POST' else None,
        instance=assignment,
        organization=organization,
        initial={'shift': current_shift.shift_id if current_shift else None},
    )
    if request.method == 'POST' and form.is_valid():
        shift = form.cleaned_data.get('shift')
        with transaction.atomic():
            form.save()
            if shift is None:
                assignment.scheduled_shifts.all().delete()
            elif current_shift is None:
                EventAssignmentShift.objects.create(
                    event_assignment=assignment,
                    shift=shift,
                    created_by=request.user,
                )
            elif current_shift.shift_id != shift.pk:
                current_shift.shift = shift
                current_shift.updated_by = request.user
                current_shift.save(update_fields=['shift', 'updated_by', 'updated_at'])
        messages.success(request, f'Participação de {assignment.staff_member.full_name} atualizada.')
        return redirect(team_url)

    return render(
        request,
        'crud/form.html',
        {
            **_common_context(membership),
            'event': event,
            'form': form,
            'page_title': f'Participação de {assignment.staff_member.full_name}',
            'page_description': (
                f'Situação, turno previsto e observações em {event.name}. '
                'O cadastro da pessoa não é alterado aqui.'
            ),
            'cancel_url': team_url,
            'shift_catalog_url': reverse('staff:shift_list', args=[org_slug]),
        },
    )


@login_required
def assignment_shifts(request, org_slug, assignment_id):
    """Legacy shift page; the shift is now edited with the participation."""
    return redirect('staff:assignment_edit', org_slug=org_slug, pk=assignment_id)


@login_required
def assignment_shift_edit(request, org_slug, assignment_id, shift_id):
    return redirect('staff:assignment_edit', org_slug=org_slug, pk=assignment_id)


@login_required
def shift_list(request, org_slug):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    organization = membership.organization
    shifts = Shift.objects.filter(organization=organization).order_by('name')
    return render(
        request,
        'staff/shift_list.html',
        {
            **_common_context(membership),
            'shifts': shifts,
        },
    )


@login_required
def shift_create(request, org_slug):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    organization = membership.organization
    return _shift_form(request, membership, None, organization)


@login_required
def shift_edit(request, org_slug, pk):
    membership = get_membership(request, org_slug)
    require_manager(membership)
    organization = membership.organization
    shift = get_object_or_404(Shift, organization=organization, pk=pk)
    return _shift_form(request, membership, shift, organization)


def _shift_form(request, membership, instance, organization):
    return _save_form(
        request,
        membership,
        ShiftForm,
        instance,
        title='Editar turno' if instance else 'Novo turno',
        description='Cadastre um turno reutilizável para a organização. Depois, vincule-o a uma participação.',
        cancel_url=reverse('staff:shift_list', args=[organization.slug]),
        success_url=reverse('staff:shift_list', args=[organization.slug]),
    )
