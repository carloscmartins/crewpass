from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from django.urls import reverse

from .models import Organization, OrganizationMembership


@login_required
def dashboard(request):
    memberships = OrganizationMembership.objects.filter(
        user=request.user,
        is_active=True,
        organization__is_active=True,
    ).select_related('organization')
    choices = list(memberships)
    if len(choices) == 1:
        membership = choices[0]
        if membership.role == OrganizationMembership.Role.OPERATOR:
            return redirect(reverse('access_control:event_list', args=[membership.organization.slug], query={'enter': 1}))
        return redirect('events:list', org_slug=membership.organization.slug)
    return render(request, 'organizations/dashboard.html', {'memberships': choices})


@login_required
def organization_detail(request, slug):
    organization = get_object_or_404(
        Organization.objects.filter(
            memberships__user=request.user,
            memberships__is_active=True,
            is_active=True,
        ),
        slug=slug,
    )
    membership = get_object_or_404(
        OrganizationMembership,
        organization=organization,
        user=request.user,
        is_active=True,
    )
    return render(
        request,
        'organizations/detail.html',
        {'organization': organization, 'membership': membership},
    )
