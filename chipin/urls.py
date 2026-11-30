from django.urls import path
from . import views

app_name = 'chipin'

urlpatterns = [
   path("", views.home, name="home"),
   path('create_group/', views.create_group, name='create_group'),
   path('group/<int:group_id>/', views.group_detail, name='group_detail'),
   path('group/<int:group_id>/invite/', views.invite_users, name='invite_users'),
   path('group/<int:group_id>/accept/', views.accept_invite, name='accept_invite'),
   path('group/<int:group_id>/delete/', views.delete_group, name='delete_group'),
   path('delete-join-request/<int:request_id>/', views.delete_join_request, name='delete_join_request'),
   path('group/<int:group_id>/request-to-join/', views.request_to_join_group, name='request_to_join_group'),
   path('group/<int:group_id>/leave/', views.leave_group, name='leave_group'),
   path('group/<int:group_id>/request/<int:request_id>/vote/<str:vote>/', views.vote_on_join_request, name='vote_on_join_request'),
   path('group/<int:group_id>/reject_invite/', views.reject_invite, name='reject_invite'),
   path('group/<int:group_id>/kick/<int:user_id>/', views.kick_member, name='kick_member'),
   path('group/<int:group_id>/cancel_invite/<int:user_id>/', views.cancel_invite, name='cancel_invite'),
   path('group/<int:group_id>/edit/<int:edit_comment_id>/', views.group_detail, name='edit_comment'),
   path('comment/<int:comment_id>/edit/', views.edit_comment, name='edit_comment'),
   path('comment/<int:comment_id>/delete/', views.delete_comment, name='delete_comment'),
   path('group/<int:group_id>/create_event/', views.create_event, name='create_event'),
   path('group/<int:group_id>/event/<int:event_id>/join/', views.join_event, name='join_event'),
   path('group/<int:group_id>/event/<int:event_id>/update_status/', views.update_event_status, name='update_event_status'),
   path('group/<int:group_id>/event/<int:event_id>/leave/', views.leave_event, name='leave_event'),
   path('group/<int:group_id>/event/<int:event_id>/delete/', views.delete_event, name='delete_event'),
   path('top-up/', views.top_up_balance, name='top_up_balance'),
   path('group/<int:group_id>/event/<int:event_id>/transfer/', views.transfer_funds, name='transfer_funds'),
   path('delete-account/', views.delete_account, name='delete_account'),
]