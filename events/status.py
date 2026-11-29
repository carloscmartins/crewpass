from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import transaction

from access_control.models import Movement

from .models import Event


@dataclass(frozen=True)
class StatusTransition:
    source: str
    target: str
    title: str
    description: str
    points: tuple
    submit_label: str
    success_message: str
    danger: bool = False


TRANSITIONS = {
    'activate': StatusTransition(
        source=Event.Status.PLANNING,
        target=Event.Status.ACTIVE,
        title='Ativar evento',
        description='A portaria passa a aceitar entradas e saídas.',
        points=(
            'Operadores autorizados passam a ver o evento na portaria.',
            'A equipe e as pulseiras continuam editáveis durante a operação.',
        ),
        submit_label='Ativar evento',
        success_message='Evento ativo. A portaria já pode registrar entradas e saídas.',
    ),
    'finish': StatusTransition(
        source=Event.Status.ACTIVE,
        target=Event.Status.FINISHED,
        title='Encerrar evento',
        description='Use ao fim da operação.',
        points=(
            'A portaria deixa de aceitar entradas e saídas.',
            'A equipe e as pulseiras ficam somente para consulta.',
            'Acompanhamento, histórico e exportações continuam disponíveis.',
            'Pessoas ainda presentes continuam com a permanência em andamento; nenhuma saída é registrada automaticamente.',
            'O evento pode ser reaberto depois, se necessário.',
        ),
        submit_label='Encerrar evento',
        success_message='Evento encerrado. Os registros continuam disponíveis para consulta.',
    ),
    'reopen': StatusTransition(
        source=Event.Status.FINISHED,
        target=Event.Status.ACTIVE,
        title='Reabrir evento',
        description='O evento volta a ficar ativo.',
        points=(
            'A portaria volta a aceitar entradas e saídas.',
            'A equipe e as pulseiras voltam a ser editáveis.',
        ),
        submit_label='Reabrir evento',
        success_message='Evento reaberto e ativo novamente.',
    ),
    'cancel': StatusTransition(
        source=Event.Status.PLANNING,
        target=Event.Status.CANCELLED,
        title='Cancelar evento',
        description='Use quando o evento não vai acontecer.',
        points=(
            'A equipe e as pulseiras ficam somente para consulta.',
            'O evento continua na lista, marcado como cancelado.',
            'Esta ação não pode ser desfeita pela tela.',
        ),
        submit_label='Cancelar evento',
        success_message='Evento cancelado.',
        danger=True,
    ),
}


@transaction.atomic
def change_event_status(event, action):
    transition = TRANSITIONS[action]
    current = Event.objects.select_for_update().get(pk=event.pk, organization_id=event.organization_id)
    if current.status != transition.source:
        raise ValidationError(
            f'O evento está {current.get_status_display().lower()}; atualize a página e tente novamente.'
        )
    if action == 'cancel' and Movement.objects.filter(event=current).exists():
        raise ValidationError('Eventos com movimentações registradas não podem ser cancelados; encerre o evento.')
    current.status = transition.target
    current.save(update_fields=['status', 'updated_at'])
    return current


def available_actions(event):
    return [key for key, transition in TRANSITIONS.items() if transition.source == event.status]
