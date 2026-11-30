import profile
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.models import User
from django.utils import timezone
from django.conf import settings
from urllib3 import request
from .models import Group, Invite
from .forms import GroupCreationForm, CommentForm
from django.urls import reverse
from .models import GroupJoinRequest, Comment
from .models import Event
from .forms import GroupCreationForm, CommentForm, TopUpForm, DeleteAccountForm
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from .models import Group, Invite, GroupJoinRequest, Comment, Event, Transaction
from django.contrib.auth import logout
from django.db.models import Q

@login_required
def home(request):
    user = request.user
    pending_invitations = user.pending_invitations.all()
    user_groups = user.group_memberships.all()
    user_join_requests = GroupJoinRequest.objects.filter(user=user)
    available_groups = Group.objects.exclude(members=user).exclude(join_requests__user=user)
    
    # Fetch logged transactions for the user
    transactions = Transaction.objects.filter(user=user).select_related('event').order_by('-timestamp')

    context = {
        'pending_invitations': pending_invitations,
        'user_groups': user_groups,
        'user_join_requests': user_join_requests,
        'available_groups': available_groups,
        'balance': user.profile.balance,
        'transactions': transactions,
    }
    return render(request, 'chipin/home.html', context)

@login_required
def create_group(request):
    if request.method == 'POST':
        form = GroupCreationForm(request.POST, user=request.user)
        if form.is_valid():
            group = form.save()
            messages.success(request, f'Group "{group.name}" created successfully!')
            return redirect('chipin:group_detail', group_id=group.id)
    else:
        form = GroupCreationForm(user=request.user)
    return render(request, 'chipin/create_group.html', {'form': form})

@login_required
def group_detail(request, group_id, edit_comment_id=None):
    group = get_object_or_404(Group, id=group_id)
    is_member = request.user in group.members.all()

    # Only fetch comments for group members
    comments = group.comments.all().order_by('-created_at') if is_member else []
    events = group.events.all()

    # Comment handling restricted to members
    comment_to_edit = None
    form = None
    if is_member:
        if edit_comment_id:
            comment_to_edit = get_object_or_404(Comment, id=edit_comment_id)
            if comment_to_edit.user != request.user:
                return redirect('chipin:group_detail', group_id=group.id)

        if request.method == 'POST':
            if comment_to_edit:
                form = CommentForm(request.POST, instance=comment_to_edit)
            else:
                form = CommentForm(request.POST)
            if form.is_valid():
                comment = form.save(commit=False)
                comment.user = request.user
                comment.group = group
                comment.save()
                return redirect('chipin:group_detail', group_id=group.id)
        else:
            form = CommentForm(instance=comment_to_edit) if comment_to_edit else CommentForm()

    # Calculate event share and gather joined member info
    event_share_info = {}
    for event in events:
        user_has_joined = request.user in event.members.all()
        event_share = event.calculate_share()
        share_if_joined = event_share if user_has_joined else event.calculate_share(extra_members=1)
        user_eligible = request.user.profile.max_spend >= share_if_joined
        
        event_share_info[event] = {
            'share': event_share,
            'eligible': user_eligible,
            'status': event.status,
            'joined': user_has_joined,
            'members': event.members.all()  # Pass members who joined this event
        }

    return render(request, 'chipin/group_detail.html', {
        'group': group,
        'comments': comments,
        'form': form,
        'comment_to_edit': comment_to_edit,
        'events': events,
        'event_share_info': event_share_info,
        'is_member': is_member,
    })

@login_required
def delete_group(request, group_id):
    group = get_object_or_404(Group, id=group_id)
    if request.user == group.admin:
        group.delete()
        messages.success(request, f'Group "{group.name}" has been deleted.')
    else:
        messages.error(request, "You do not have permission to delete this group.")
    return redirect('chipin:home')

@login_required
def invite_users(request, group_id):
    group = get_object_or_404(Group, id=group_id)
    if request.user != group.admin:
        messages.error(request, "Only the group administrator can invite users.")
        return redirect('chipin:group_detail', group_id=group.id)
    excluded_ids = list(group.members.values_list('id', flat=True)) + list(group.invited_users.values_list('id', flat=True))
    users_not_in_group = User.objects.exclude(id__in=excluded_ids)

    if request.method == 'POST':
        user_id = request.POST.get('user_id')
        invited_user = get_object_or_404(User, id=user_id)      
        
        if invited_user in group.invited_users.all():
            messages.info(request, f'{invited_user.profile.nickname} has already been invited.')
        else:
            group.invited_users.add(invited_user)
            messages.success(request, f'Invitation sent to {invited_user.profile.nickname}.')
        return redirect('chipin:group_detail', group_id=group.id)  

    return render(request, 'chipin/invite_users.html', {
        'group': group,
        'users_not_in_group': users_not_in_group
    })

@login_required
def accept_invite(request, group_id):
    group = get_object_or_404(Group, id=group_id)
    # Only the logged-in user can accept their own invitation
    invited_user = request.user
    if invited_user in group.members.all():
        messages.info(request, f'{invited_user.profile.nickname} is already a member of the group "{group.name}".')
    elif invited_user in group.invited_users.all():
        group.members.add(invited_user)
        group.invited_users.remove(invited_user)  # Remove from invited list
        messages.success(request, f'{invited_user.profile.nickname} has successfully joined the group "{group.name}".')
    else:
        messages.error(request, "You are not invited to join this group.")
    return redirect('chipin:group_detail', group_id=group.id)

@login_required
def request_to_join_group(request, group_id):
    group = get_object_or_404(Group, id=group_id)
    # Check if the user is already a member
    if request.user in group.members.all():
        messages.info(request, "You are already a member of this group.")
        return redirect('chipin:group_detail', group_id=group.id)
    # Check if the user has already submitted a join request
    join_request, created = GroupJoinRequest.objects.get_or_create(user=request.user, group=group)
    if created:
        messages.success(request, "Your request to join the group has been submitted.")
    else:
        messages.info(request, "You have already requested to join this group.")
    return redirect('chipin:group_detail', group_id=group.id)

@login_required
def delete_join_request(request, request_id):
    join_request = get_object_or_404(GroupJoinRequest, id=request_id, user=request.user)
    # Ensure the logged-in user can only delete their own join requests
    if join_request.user == request.user:
        join_request.delete()
        messages.success(request, "Your join request has been successfully deleted.")
    else:
        messages.error(request, "You are not authorised to delete this join request.")
    return redirect('chipin:home')  
    
@login_required
def leave_group(request, group_id):
    group = get_object_or_404(Group, id=group_id)
    # Check if the user is a member of the group
    if request.user in group.members.all():
        group.members.remove(request.user)  # Remove the user from the group
        messages.success(request, f'You have left the group {group.name}.')
    else:
        messages.error(request, 'You are not a member of this group.') 
    return redirect('chipin:home')  

@login_required
def vote_on_join_request(request, group_id, request_id, vote):
    group = get_object_or_404(Group, id=group_id)
    join_request = get_object_or_404(GroupJoinRequest, id=request_id) 

    # 1. Verification checks
    if request.user not in group.members.all():
        messages.error(request, "You must be a member of the group to vote.")
        return redirect('chipin:group_detail', group_id=group.id)  

    if join_request.has_user_voted(request.user):
        messages.info(request, "You have already voted on this request.")
        return redirect('chipin:group_detail', group_id=group.id)

    # 2. Register the vote choice
    if vote == 'approve':
        join_request.approved_votes.add(request.user)
        messages.success(request, "Your approval vote has been recorded.")
    elif vote == 'reject':
        join_request.rejected_votes.add(request.user)
        messages.info(request, "Your rejection vote has been recorded.")
    else:
        messages.error(request, "Invalid vote action.")
        return redirect('chipin:group_detail', group_id=group.id)

    # 3. Evaluate voting status
    total_members = group.members.count()
    if total_members > 0:
        approval_count = join_request.approved_votes.count()
        rejection_count = join_request.rejected_votes.count()

        # Check if >60% approved
        if (approval_count / total_members) >= 0.6:
            join_request.is_approved = True
            group.members.add(join_request.user)
            join_request.delete()  # Clean up request after approval
            messages.success(request, f"{join_request.user.profile.nickname} has been approved and added to the group!")

        # Optional: Check if rejections make >60% approval impossible (e.g. >40% rejected)
        elif (rejection_count / total_members) > 0.4:
            join_request.delete()  # Clean up rejected request
            messages.warning(request, f"Join request for {join_request.user.profile.nickname} was rejected.")

    return redirect('chipin:group_detail', group_id=group.id)

@login_required
def reject_invite(request, group_id):
    group = get_object_or_404(Group, id=group_id)
    
    # Query database directly using user ID for exact match
    if group.invited_users.filter(id=request.user.id).exists():
        group.invited_users.remove(request.user)
        messages.success(request, f'You have declined the invitation to join "{group.name}".')
    else:
        messages.error(request, 'You do not have a pending invitation for this group.')
        
    return redirect('chipin:home')

@login_required
def kick_member(request, group_id, user_id):
    group = get_object_or_404(Group, id=group_id)
    
    if request.user != group.admin:
        messages.error(request, "Only the group administrator can kick members.")
        return redirect('chipin:group_detail', group_id=group.id)
    
    user_to_kick = get_object_or_404(User, id=user_id)
    
    if user_to_kick == group.admin:
        messages.error(request, "The administrator cannot be kicked from the group.")
        return redirect('chipin:group_detail', group_id=group.id)

    if user_to_kick in group.members.all():
        group.members.remove(user_to_kick)
        messages.success(request, f'{user_to_kick.profile.nickname} has been removed from the group.')
    else:
        messages.error(request, 'That user is not a member of this group.')

    return redirect('chipin:group_detail', group_id=group.id)

@login_required
def cancel_invite(request, group_id, user_id):
    group = get_object_or_404(Group, id=group_id)
    
    # Only group admins can cancel invites
    if request.user != group.admin:
        messages.error(request, "Only the group administrator can cancel invitations.")
        return redirect('chipin:group_detail', group_id=group.id)
    
    user_to_remove = get_object_or_404(User, id=user_id)
    
    if user_to_remove in group.invited_users.all():
        group.invited_users.remove(user_to_remove)
        messages.success(request, f'Invitation for {user_to_remove.profile.nickname} has been canceled.')
    else:
        messages.info(request, f'{user_to_remove.profile.nickname} does not have a pending invitation.')
        
    return redirect('chipin:group_detail', group_id=group.id)

@login_required
def edit_comment(request, comment_id):
    comment = get_object_or_404(Comment, id=comment_id)
    if comment.user != request.user:  # Ensure only the comment author can edit
        return redirect('chipin:group_detail', group_id=comment.group.id)
    if request.method == 'POST':
        form = CommentForm(request.POST, instance=comment)
        if form.is_valid():
            form.save()
            return redirect('chipin:group_detail', group_id=comment.group.id)
    else:
        form = CommentForm(instance=comment)
    return render(request, 'chipin/edit_comment.html', {'form': form, 'comment': comment})

@login_required
def delete_comment(request, comment_id):
    comment = get_object_or_404(Comment, id=comment_id)
    if comment.user == request.user or request.user == comment.group.admin:  # Allow author or group admin to delete
        comment.delete()
    return redirect('chipin:group_detail', group_id=comment.group.id)

@login_required
def create_event(request, group_id):
    group = get_object_or_404(Group, id=group_id)
    if request.user != group.admin:
        messages.error(request, "Only the group administrator can create events.")
        return redirect('chipin:group_detail', group_id=group.id)
    if request.method == 'POST':
        event_name = request.POST.get('name')
        event_date = request.POST.get('date')
        total_spend = request.POST.get('total_spend')
        event = Event.objects.create(
            name=event_name,
            date=event_date,
            total_spend=total_spend,
            group=group
        )
        messages.success(request, f'Event "{event_name}" created successfully!')
        return redirect('chipin:group_detail', group_id=group.id)
    return render(request, 'chipin/create_event.html', {'group': group})

@login_required
def join_event(request, group_id, event_id):
    group = get_object_or_404(Group, id=group_id)
    event = get_object_or_404(Event, id=event_id, group=group)

    if event.status == Event.Status.ARCHIVED:
        messages.error(request, "This event is archived, and no further actions are allowed.")
        return redirect('chipin:group_detail', group_id=group.id)

    if request.user not in group.members.all():
        messages.error(request, "You must be a member of the group to join this event.")
        return redirect('chipin:group_detail', group_id=group.id)

    if request.user in event.members.all():
        messages.info(request, "You have already joined this event.")
        return redirect('chipin:group_detail', group_id=group.id)

    # Check eligibility using the projected share (including this user)
    projected_share = event.calculate_share(extra_members=1)
    if request.user.profile.max_spend < projected_share:
        messages.error(request, f"Your max spend of ${request.user.profile.max_spend} is too low to join this event.")
        return redirect('chipin:group_detail', group_id=group.id)

    event.members.add(request.user)
    messages.success(request, f"You have successfully joined the event '{event.name}'.")
    event.check_status()
    event.save()
    return redirect('chipin:group_detail', group_id=group.id)


@login_required
def leave_event(request, group_id, event_id):
    group = get_object_or_404(Group, id=group_id)
    event = get_object_or_404(Event, id=event_id, group=group)

    if event.status == Event.Status.ARCHIVED:
        messages.error(request, "This event is archived, and no further actions are allowed.")
        return redirect('chipin:group_detail', group_id=group.id)

    if request.user not in event.members.all():
        messages.error(request, "You are not a member of this event.")
        return redirect('chipin:group_detail', group_id=group.id)

    event.members.remove(request.user)
    messages.success(request, f"You have successfully left the event '{event.name}'.")
    event.check_status()
    event.save()
    return redirect('chipin:group_detail', group_id=group.id)


@login_required
def transfer_funds(request, group_id, event_id):
    group = get_object_or_404(Group, id=group_id)
    event = get_object_or_404(Event, id=event_id, group=group)

    # 1. Security Check: Admin only
    if request.user != group.admin:
        messages.error(request, "Only the group administrator can transfer funds.")
        return redirect('chipin:group_detail', group_id=group.id)

    # 2. Validation: Must not already be archived (or must be Pending per spec)
    if event.status == Event.Status.ARCHIVED:
        messages.error(request, "This event has already been archived.")
        return redirect('chipin:group_detail', group_id=group.id)

    participants = list(event.members.select_related('profile'))
    if not participants:
        messages.error(request, "Cannot transfer funds: no members have joined this event.")
        return redirect('chipin:group_detail', group_id=group.id)

    share_amount = event.calculate_share()

    try:
        with transaction.atomic():
            # Lock event row and all involved user profiles to prevent race conditions
            event = Event.objects.select_for_update().get(id=event.id)
            if event.status == Event.Status.ARCHIVED:
                raise ValueError("Event was already archived.")

            user_ids = {p.id for p in participants} | {group.admin.id}
            profiles = {
                p.user_id: p 
                for p in group.admin.profile.__class__.objects.select_for_update().filter(user_id__in=user_ids)
            }

            # 3. Validate sufficient funds for all participating members
            insufficient_users = [
                p.profile.nickname for p in participants
                if profiles[p.id].balance < share_amount
            ]
            if insufficient_users:
                names = ", ".join(insufficient_users)
                messages.error(request, f"Transfer aborted. Insufficient funds for: {names}.")
                return redirect('chipin:group_detail', group_id=group.id)

            # 4. Deduct share from each participating member and log transaction
            transactions_to_create = []
            admin_participating = False

            for participant in participants:
                if participant.id == group.admin.id:
                    admin_participating = True
                    continue  # Admin pays their share out of pocket; doesn't transfer to themselves

                member_profile = profiles[participant.id]
                member_profile.balance -= share_amount
                member_profile.save(update_fields=['balance'])

                transactions_to_create.append(
                    Transaction(
                        user=participant,
                        event=event,
                        amount=share_amount
                    )
                )

            # 5. Update Admin's Balance (total_spend minus admin's share if participating)
            admin_share = share_amount if admin_participating else Decimal('0.00')
            amount_credited_to_admin = event.total_spend - admin_share

            admin_profile = profiles[group.admin.id]
            admin_profile.balance += amount_credited_to_admin
            admin_profile.save(update_fields=['balance'])

            if amount_credited_to_admin > 0:
                transactions_to_create.append(
                    Transaction(
                        user=group.admin,
                        event=event,
                        amount=amount_credited_to_admin
                    )
                )

            # Bulk insert all transactions for optimal performance (1-2s for 100+ members)
            Transaction.objects.bulk_create(transactions_to_create)

            # 6. Post-Transfer Event Lock
            event.status = Event.Status.ARCHIVED
            event.archived_at = timezone.now()
            event.save(update_fields=['status', 'archived_at'])

        messages.success(
            request,
            f"Funds transferred successfully (${share_amount} per member; ${amount_credited_to_admin} credited to admin). Event '{event.name}' is now Archived."
        )

    except Exception as e:
        messages.error(request, f"An error occurred during transfer. All changes were rolled back. ({e})")

    return redirect('chipin:group_detail', group_id=group.id)

@login_required
def update_event_status(request, group_id, event_id):
    group = get_object_or_404(Group, id=group_id)
    event = get_object_or_404(Event, id=event_id, group=group)
    # Ensure that only the group admin can update the event status
    if request.user != group.admin:
        messages.error(request, "Only the group administrator can update the event status.")
        return redirect('chipin:group_detail', group_id=group.id)
    # Calculate the share per member
    event_share = event.calculate_share()
    # Check if all members can afford the event share
    sufficient_funds = True
    for member in group.members.all():
        if member.profile.max_spend < event_share:
            sufficient_funds = False
            break
    # Update the event status based on the members' ability to cover the share
    if sufficient_funds:
        event.status = "Active"
        messages.success(request, f"The event '{event.name}' is now Active. All members can cover the cost.")
    else:
        event.status = "Pending"
        messages.warning(request, f"The event '{event.name}' remains Pending. Some members cannot cover the cost.")
    # Save the updated event status
    event.save()
    return redirect('chipin:group_detail', group_id=group.id)

@login_required
def delete_event(request, group_id, event_id):
    group = get_object_or_404(Group, id=group_id)
    event = get_object_or_404(Event, id=event_id, group=group)
    # Ensure only the group admin can delete the event
    if request.user != group.admin:
        messages.error(request, "Only the group administrator can delete events.")
        return redirect('chipin:group_detail', group_id=group.id)
    # Delete the event
    event.delete()
    messages.success(request, f"The event '{event.name}' has been deleted.")
    return redirect('chipin:group_detail', group_id=group.id)

@login_required
def delete_account(request):
    user = request.user
    admin_groups = list(user.admin_groups.all())

    if request.method == 'POST':
        form = DeleteAccountForm(request.POST, user=user)
        if form.is_valid():
            with transaction.atomic():
                # 1. Archive all transactions involving this user or events in their admin groups
                affected_transactions = Transaction.objects.filter(
                    Q(user=user) | Q(event__group__in=admin_groups)
                ).select_related('user', 'event')

                for tx in affected_transactions:
                    if tx.user_id == user.id and not tx.archived_username:
                        tx.archived_username = user.username
                    if tx.event and tx.event.group in admin_groups and not tx.archived_event_name:
                        tx.archived_event_name = tx.event.name
                    tx.is_archived = True
                    tx.save(update_fields=['archived_username', 'archived_event_name', 'is_archived'])

                # 2. Update any non-archived events the user had joined in other groups
                joined_events = list(user.event_memberships.exclude(status=Event.Status.ARCHIVED))
                user.event_memberships.clear()
                for event in joined_events:
                    event.check_status()
                    event.save(update_fields=['status'])

                # 3. Log out and delete user (cascades to Profile, admin_groups, Comments, etc.,
                #    while keeping Transaction rows intact with SET_NULL)
                logout(request)
                user.delete()

            messages.success(request, "Your account has been deleted. Transfer records have been archived.")
            return redirect('chipin:home')
    else:
        form = DeleteAccountForm(user=user)

    return render(request, 'chipin/delete_account.html', {
        'form': form,
        'admin_groups': admin_groups,
    })

@login_required
def top_up_balance(request):
    profile = request.user.profile

    if request.method == 'POST':
        form = TopUpForm(request.POST)
        if form.is_valid():
            amount = form.cleaned_data['amount']
            profile.balance += amount
            profile.save()
            messages.success(request, f"${amount:.2f} has been added to your balance.")
            return redirect('chipin:home')
    else:
        form = TopUpForm()

    return render(request, 'chipin/top_up.html', {
        'form': form,
        'balance': profile.balance
    })