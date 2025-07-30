from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.db.models import Count, Q
from django.utils import timezone
from datetime import datetime, timedelta
import json
import csv
from .notifications import send_ticket_notification

from .models import Ticket, Category, UserProfile, TicketMessage, Budget
from .forms import UserLoginForm, AdminLoginForm, TicketForm, TicketMessageForm, TicketUpdateForm


def landing_page(request):
    """Landing page with loading screen"""
    return render(request, 'tickets/landing.html')


def login_view(request):
    """Handle both user and admin login"""
    if request.method == 'POST':
        login_type = request.POST.get('login_type', 'user')
        
        if login_type == 'admin':
            email = request.POST.get('username')  # The form field is named 'username' but contains email
            password = request.POST.get('password')
            
            try:
                # Find user by email
                user = User.objects.get(email=email)
                # Authenticate with username and password
                authenticated_user = authenticate(request, username=user.username, password=password)
                
                if authenticated_user:
                    # Check if user is admin
                    try:
                        profile = authenticated_user.userprofile
                        if profile.is_admin:
                            login(request, authenticated_user)
                            return redirect('admin_dashboard')
                        else:
                            messages.error(request, 'You do not have admin privileges.')
                    except UserProfile.DoesNotExist:
                        messages.error(request, 'User profile not found.')
                else:
                    messages.error(request, 'Invalid email or password.')
            except User.DoesNotExist:
                messages.error(request, 'No user found with this email address.')
        else:
            form = UserLoginForm(request.POST)
            if form.is_valid():
                username = form.cleaned_data['username']
                try:
                    user = User.objects.get(username=username)
                    login(request, user)
                    return redirect('user_dashboard')
                except User.DoesNotExist:
                    messages.error(request, 'Username not found.')
    
    return render(request, 'tickets/login.html')


@login_required
def user_dashboard(request):
    """User dashboard with tickets and statistics"""
    user_tickets = Ticket.objects.filter(user=request.user)
    
    # Statistics
    stats = {
        'total_tickets': user_tickets.count(),
        'open_tickets': user_tickets.filter(status='open').count(),
        'in_progress_tickets': user_tickets.filter(status='in_progress').count(),
        'resolved_tickets': user_tickets.filter(status='resolved').count(),
    }
    
    # Recent tickets
    recent_tickets = user_tickets[:5]
    
    context = {
        'stats': stats,
        'recent_tickets': recent_tickets,
        'user': request.user
    }
    
    return render(request, 'tickets/user_dashboard.html', context)


@login_required
def admin_dashboard(request):
    """Admin dashboard with comprehensive statistics"""
    if not request.user.userprofile.is_admin:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('login')

    # Get statistics
    total_tickets = Ticket.objects.count()
    open_tickets = Ticket.objects.filter(status='open').count()
    in_progress_tickets = Ticket.objects.filter(status='in_progress').count()
    resolved_tickets = Ticket.objects.filter(status='resolved').count()
    
    # Priority statistics
    priority_stats = {
        'high': Ticket.objects.filter(priority='high', status__in=['open', 'in_progress']).count(),
        'medium': Ticket.objects.filter(priority='medium', status__in=['open', 'in_progress']).count(),
        'low': Ticket.objects.filter(priority='low', status__in=['open', 'in_progress']).count(),
        'urgent': Ticket.objects.filter(priority='urgent', status__in=['open', 'in_progress']).count()
    }
    
    # Category statistics
    category_stats = Category.objects.annotate(
        ticket_count=Count('ticket')
    ).order_by('-ticket_count')
    
    # Recent tickets
    recent_tickets = Ticket.objects.select_related('user', 'category').order_by('-created_at')[:10]
    
    # Monthly ticket trends (last 6 months)
    monthly_data = []
    for i in range(6):
        date = timezone.now() - timedelta(days=30*i)
        month_tickets = Ticket.objects.filter(
            created_at__year=date.year,
            created_at__month=date.month
        ).count()
        monthly_data.append({
            'month': date.strftime('%B'),
            'count': month_tickets
        })
    monthly_data.reverse()
    
    # Budget information
    budgets = Budget.objects.select_related('category').all()
    
    context = {
        'total_tickets': total_tickets,
        'open_tickets': open_tickets,
        'in_progress_tickets': in_progress_tickets,
        'resolved_tickets': resolved_tickets,
        'priority_stats': priority_stats,
        'category_stats': category_stats,
        'recent_tickets': recent_tickets,
        'monthly_data': json.dumps(monthly_data),
        'budgets': budgets,
    }
    
    return render(request, 'tickets/admin_dashboard.html', context)


@login_required
def analytics_dashboard(request):
    """Analytics dashboard with comprehensive statistics"""
    if not request.user.userprofile.is_admin:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('login')

    tickets = Ticket.objects.all()
    total_tickets = tickets.count()
    resolved_tickets = tickets.filter(status='resolved').count()
    open_tickets = tickets.filter(status='open').count()
    
    # Calculate average resolution time
    resolved_tickets_with_time = tickets.filter(status='resolved', resolved_at__isnull=False)
    resolution_times = [ticket.resolved_at - ticket.created_at for ticket in resolved_tickets_with_time]
    if resolution_times:
        average_resolution_time = sum(resolution_times, timedelta()) / len(resolution_times)
        average_resolution_time = average_resolution_time.days
    else:
        average_resolution_time = 0

    # Department-wise statistics
    department_stats = {}
    for department in UserProfile.objects.values_list('department', flat=True).distinct():
        if department:
            department_tickets = tickets.filter(user__userprofile__department=department)
            department_stats[department] = {
                'total': department_tickets.count(),
                'resolved': department_tickets.filter(status='resolved').count(),
                'open': department_tickets.filter(status='open').count()
            }

    # Office-wise statistics
    office_stats = {}
    for office in UserProfile.objects.values_list('office_name', flat=True).distinct():
        if office:
            office_tickets = tickets.filter(user__userprofile__office_name=office)
            office_stats[office] = {
                'total': office_tickets.count(),
                'resolved': office_tickets.filter(status='resolved').count(),
                'open': office_tickets.filter(status='open').count()
            }

    # Category-wise statistics
    category_stats = {}
    for category in Category.objects.all():
        category_tickets = tickets.filter(category=category)
        category_stats[category.name] = {
            'total': category_tickets.count(),
            'resolved': category_tickets.filter(status='resolved').count(),
            'open': category_tickets.filter(status='open').count()
        }

    # Priority-wise statistics
    priority_stats = {}
    for priority in ['low', 'medium', 'high']:
        priority_tickets = tickets.filter(priority=priority)
        priority_stats[priority] = {
            'total': priority_tickets.count(),
            'resolved': priority_tickets.filter(status='resolved').count(),
            'open': priority_tickets.filter(status='open').count()
        }

    context = {
        'total_tickets': total_tickets,
        'resolved_tickets': resolved_tickets,
        'open_tickets': open_tickets,
        'average_resolution_time': average_resolution_time,
        'category_stats': category_stats,
        'priority_stats': priority_stats,
        'department_stats': department_stats,
        'office_stats': office_stats,
    }
    return render(request, 'tickets/analytics_dashboard.html', context)


@login_required
def budget_management(request):
    """Budget management dashboard showing spending by category, priority, department, and office"""
    if not request.user.userprofile.is_admin:
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('login')

    # Get all resolved tickets with spending
    resolved_tickets = Ticket.objects.filter(status='resolved', spending__isnull=False)
    
    # Calculate total spending
    total_spending = resolved_tickets.aggregate(Sum('spending'))['spending__sum'] or 0
    
    # Calculate spending by category
    category_spending = {}
    for category in Category.objects.all():
        category_tickets = resolved_tickets.filter(category=category)
        spending = category_tickets.aggregate(Sum('spending'))['spending__sum'] or 0
        category_spending[category.name] = spending
    
    # Calculate spending by priority
    priority_spending = {}
    for priority in ['low', 'medium', 'high']:
        priority_tickets = resolved_tickets.filter(priority=priority)
        spending = priority_tickets.aggregate(Sum('spending'))['spending__sum'] or 0
        priority_spending[priority] = spending

    # Calculate spending by department
    department_spending = {}
    for department in UserProfile.objects.values_list('department', flat=True).distinct():
        if department:
            department_tickets = resolved_tickets.filter(user__userprofile__department=department)
            spending = department_tickets.aggregate(Sum('spending'))['spending__sum'] or 0
            department_spending[department] = spending

    # Calculate spending by office
    office_spending = {}
    for office in UserProfile.objects.values_list('office_name', flat=True).distinct():
        if office:
            office_tickets = resolved_tickets.filter(user__userprofile__office_name=office)
            spending = office_tickets.aggregate(Sum('spending'))['spending__sum'] or 0
            office_spending[office] = spending

    # Calculate monthly spending
    monthly_spending = []
    current_month = timezone.now().month
    current_year = timezone.now().year
    
    for month in range(1, current_month + 1):
        start_date = datetime(current_year, month, 1, tzinfo=timezone.utc)
        end_date = datetime(current_year, month, month_name[month], tzinfo=timezone.utc)
        month_tickets = resolved_tickets.filter(resolved_at__range=[start_date, end_date])
        spending = month_tickets.aggregate(Sum('spending'))['spending__sum'] or 0
        monthly_spending.append({
            'month': month_name[month],
            'spending': float(spending)
        })

    context = {
        'total_spending': float(total_spending),
        'category_spending': category_spending,
        'priority_spending': priority_spending,
        'department_spending': department_spending,
        'office_spending': office_spending,
        'monthly_spending': monthly_spending,
    }
    return render(request, 'tickets/budget_management.html', context)


@login_required
def create_ticket(request):
    """Create a new support ticket"""
    if request.method == 'POST':
        form = TicketForm(request.POST)
        if form.is_valid():
            ticket = form.save(commit=False)
            ticket.user = request.user
            ticket.save()
            
            # Send notification to admin
            if send_ticket_notification(ticket):
                messages.success(request, 'Ticket created successfully! Admin has been notified.')
            else:
                messages.success(request, 'Ticket created successfully! Admin notification failed.')
            
            return redirect('ticket_list')
    else:
        form = TicketForm()
    
    return render(request, 'tickets/create_ticket.html', {'form': form})


@login_required
def ticket_detail(request, ticket_id):
    """View and manage individual ticket"""
    ticket = get_object_or_404(Ticket, id=ticket_id)
    
    # Check permissions
    is_admin = hasattr(request.user, 'userprofile') and request.user.userprofile.is_admin
    if not is_admin and ticket.user != request.user:
        messages.error(request, 'You can only view your own tickets.')
        return redirect('user_dashboard')
    
    # Handle message posting
    if request.method == 'POST':
        # Handle message posting (separate from ticket updates)
        if 'message' in request.POST:
            message = request.POST.get('message', '').strip()
            if message:
                # Create the message
                ticket_message = TicketMessage(
                    ticket=ticket,
                    user=request.user,
                    message=message
                )
                ticket_message.save()
                messages.success(request, 'Message added successfully!')
                return redirect('ticket_detail', ticket_id=ticket.id)
            else:
                # Get the form with errors
                message_form = TicketMessageForm(request.POST)
                # Get the specific error message from the form
                error_msg = message_form.errors.get('message', ['This field is required.'])[0]
                messages.error(request, error_msg)
        
        # Handle ticket updates (admin only)
        elif 'update_ticket' in request.POST and is_admin:
            update_form = TicketUpdateForm(request.POST, instance=ticket)
            if update_form.is_valid():
                # First handle category and priority updates
                category = request.POST.get('category')
                priority = request.POST.get('priority')
                
                if category and priority:
                    ticket.category_id = category
                    ticket.priority = priority
                    ticket.save()
                    messages.success(request, 'Category and priority updated successfully!')
                
                # Then save the form which includes status and other fields
                update_form.save()
                messages.success(request, 'Ticket updated successfully!')
                return redirect('ticket_detail', ticket_id=ticket.id)
            else:
                messages.error(request, 'Error updating ticket. Please check the form.')
    
    # Get ticket messages
    ticket_messages = ticket.messages.select_related('user').order_by('created_at')
    
    # Forms
    message_form = TicketMessageForm()
    update_form = TicketUpdateForm(instance=ticket) if is_admin else None
    
    context = {
        'ticket': ticket,
        'ticket_messages': ticket_messages,
        'is_admin': is_admin,
        'update_form': update_form,
        'message_form': message_form,
        'categories': Category.objects.all()
    }
    
    return render(request, 'tickets/ticket_detail.html', context)


@login_required
def ticket_list(request):
    """List all tickets with filtering"""
    tickets = Ticket.objects.select_related('user', 'category', 'assigned_to')
    
    # Check if admin
    is_admin = hasattr(request.user, 'userprofile') and request.user.userprofile.is_admin
    if not is_admin:
        tickets = tickets.filter(user=request.user)
    
    # Filtering
    status_filter = request.GET.get('status')
    priority_filter = request.GET.get('priority')
    category_filter = request.GET.get('category')
    
    if status_filter:
        tickets = tickets.filter(status=status_filter)
    if priority_filter:
        tickets = tickets.filter(priority=priority_filter)
    if category_filter:
        tickets = tickets.filter(category_id=category_filter)
    
    # Get filter options
    categories = Category.objects.all()
    
    context = {
        'tickets': tickets.order_by('-created_at'),
        'categories': categories,
        'is_admin': is_admin,
        'current_status': status_filter,
        'current_priority': priority_filter,
        'current_category': category_filter,
    }
    
    return render(request, 'tickets/ticket_list.html', context)


@login_required
def export_tickets(request):
    """Export tickets to CSV"""
    # Check if admin
    try:
        if not request.user.userprofile.is_admin:
            messages.error(request, 'Access denied. Admin privileges required.')
            return redirect('admin_dashboard')
    except UserProfile.DoesNotExist:
        messages.error(request, 'User profile not found.')
        return redirect('login')
    
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="tickets_export.csv"'
    
    writer = csv.writer(response)
    writer.writerow(['ID', 'Title', 'User', 'Category', 'Status', 'Priority', 'Created', 'Resolved'])
    
    tickets = Ticket.objects.select_related('user', 'category').all()
    for ticket in tickets:
        writer.writerow([
            ticket.id,
            ticket.title,
            ticket.user.username,
            ticket.category.name,
            ticket.get_status_display(),
            ticket.get_priority_display(),
            ticket.created_at.strftime('%Y-%m-%d %H:%M'),
            ticket.resolved_at.strftime('%Y-%m-%d %H:%M') if ticket.resolved_at else 'Not resolved'
        ])
    
    return response


@login_required
def api_ticket_stats(request):
    """API endpoint for dashboard statistics"""
    # Check if admin
    try:
        if not request.user.userprofile.is_admin:
            return JsonResponse({'error': 'Access denied'}, status=403)
    except UserProfile.DoesNotExist:
        return JsonResponse({'error': 'User profile not found'}, status=403)
    
    # Get statistics
    stats = {
        'total_tickets': Ticket.objects.count(),
        'open_tickets': Ticket.objects.filter(status='open').count(),
        'in_progress_tickets': Ticket.objects.filter(status='in_progress').count(),
        'resolved_tickets': Ticket.objects.filter(status='resolved').count(),
        'high_priority': Ticket.objects.filter(priority='high').count(),
        'urgent_priority': Ticket.objects.filter(priority='urgent').count(),
    }
    
    # Category breakdown
    category_data = list(Category.objects.annotate(
        ticket_count=Count('ticket')
    ).values('name', 'ticket_count'))
    
    # Priority breakdown
    priority_data = []
    for priority, label in Ticket.PRIORITY_CHOICES:
        count = Ticket.objects.filter(priority=priority).count()
        priority_data.append({'priority': label, 'count': count})
    
    return JsonResponse({
        'stats': stats,
        'category_data': category_data,
        'priority_data': priority_data
    })


def logout_view(request):
    """Handle user logout"""
    logout(request)
    messages.success(request, 'You have been logged out successfully.')
    return redirect('landing')
