from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.db.models import Count, Avg, Q, Sum
from django.utils import timezone
from datetime import datetime, timedelta, date
import json
import calendar

from .models import Ticket, Category, UserProfile, Budget, TicketMessage
from .forms import BudgetForm


def check_admin_permission(user):
    """Check if user has admin permissions"""
    try:
        return user.userprofile.is_admin
    except UserProfile.DoesNotExist:
        return False


@login_required
def analytics_dashboard(request):
    """Comprehensive analytics dashboard"""
    if not check_admin_permission(request.user):
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('user_dashboard')
    
    # Time periods
    today = timezone.now().date()
    last_30_days = today - timedelta(days=30)
    last_90_days = today - timedelta(days=90)
    last_year = today - timedelta(days=365)
    
    # Basic statistics
    total_tickets = Ticket.objects.count()
    tickets_last_30 = Ticket.objects.filter(created_at__date__gte=last_30_days).count()
    tickets_last_90 = Ticket.objects.filter(created_at__date__gte=last_90_days).count()
    
    # Resolution metrics
    resolved_tickets = Ticket.objects.filter(status='resolved', resolved_at__isnull=False, created_at__isnull=False)
    
    # Calculate average resolution time using Python since SQLite doesn't support Avg on datetime fields
    if resolved_tickets.exists():
        total_resolution_time = sum(
            (ticket.resolved_at - ticket.created_at).total_seconds() 
            for ticket in resolved_tickets
        )
        avg_resolution_time = total_resolution_time / resolved_tickets.count()
        avg_resolution_time = timedelta(seconds=avg_resolution_time)
    else:
        avg_resolution_time = None
    
    # Category performance
    # First get basic counts using Django aggregation
    category_stats = Category.objects.annotate(
        total_tickets=Count('ticket'),
        open_tickets=Count('ticket', filter=Q(ticket__status='open')),
        resolved_tickets=Count('ticket', filter=Q(ticket__status='resolved'))
    ).order_by('-total_tickets')
    
    # Calculate average resolution time for each category using Python
    for category in category_stats:
        resolved_tickets = category.ticket_set.filter(
            status='resolved',
            resolved_at__isnull=False,
            created_at__isnull=False
        )
        
        if resolved_tickets.exists():
            total_resolution_time = sum(
                (ticket.resolved_at - ticket.created_at).total_seconds() 
                for ticket in resolved_tickets
            )
            avg_resolution_seconds = total_resolution_time / resolved_tickets.count()
            category.avg_resolution_days = timedelta(seconds=avg_resolution_seconds)
        else:
            category.avg_resolution_days = None
    
    # Priority distribution
    priority_stats = []
    for priority, label in Ticket.PRIORITY_CHOICES:
        count = Ticket.objects.filter(priority=priority).count()
        priority_stats.append({
            'priority': label,
            'count': count,
            'percentage': (count / total_tickets * 100) if total_tickets > 0 else 0
        })
    
    # Monthly trends (last 12 months)
    monthly_trends = []
    for i in range(12):
        date_obj = today.replace(day=1) - timedelta(days=30*i)
        month_tickets = Ticket.objects.filter(
            created_at__year=date_obj.year,
            created_at__month=date_obj.month
        ).count()
        month_resolved = Ticket.objects.filter(
            resolved_at__year=date_obj.year,
            resolved_at__month=date_obj.month
        ).count()
        monthly_trends.append({
            'month': date_obj.strftime('%B %Y'),
            'created': month_tickets,
            'resolved': month_resolved
        })
    monthly_trends.reverse()
    
    # User activity
    top_users = Ticket.objects.values('user__username', 'user__first_name', 'user__last_name')\
        .annotate(ticket_count=Count('id'))\
        .order_by('-ticket_count')[:10]
    
    # Response time analysis
    response_times = []
    for category in Category.objects.all():
        cat_tickets = category.ticket_set.filter(
            status='resolved',
            resolved_at__isnull=False,
            created_at__isnull=False
        )
        
        if cat_tickets.exists():
            total_seconds = sum(
                (ticket.resolved_at - ticket.created_at).total_seconds()
                for ticket in cat_tickets
            )
            avg_seconds = total_seconds / cat_tickets.count()
            avg_hours = avg_seconds / 3600
            
            response_times.append({
                'category': category.name,
                'avg_hours': round(avg_hours, 2)
            })
    
    # Satisfaction metrics (mock data for demo)
    satisfaction_data = {
        'excellent': 45,
        'good': 35,
        'average': 15,
        'poor': 5
    }
    
    context = {
        'total_tickets': total_tickets,
        'tickets_last_30': tickets_last_30,
        'tickets_last_90': tickets_last_90,
        'category_stats': category_stats,
        'priority_stats': json.dumps(priority_stats),
        'monthly_trends': json.dumps(monthly_trends),
        'top_users': top_users,
        'response_times': json.dumps(response_times),
        'satisfaction_data': json.dumps(satisfaction_data),
        'avg_resolution_time': avg_resolution_time,
    }
    
    return render(request, 'tickets/analytics_dashboard.html', context)


@login_required
def forecasting_dashboard(request):
    """Forecasting and predictive analytics"""
    if not check_admin_permission(request.user):
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('user_dashboard')
    
    # Historical data for forecasting
    today = timezone.now().date()
    
    # Get last 12 months of data
    historical_data = []
    for i in range(12):
        date_obj = today.replace(day=1) - timedelta(days=30*i)
        month_tickets = Ticket.objects.filter(
            created_at__year=date_obj.year,
            created_at__month=date_obj.month
        ).count()
        historical_data.append({
            'month': date_obj.strftime('%Y-%m'),
            'tickets': month_tickets
        })
    historical_data.reverse()
    
    # Simple linear regression for forecasting
    def calculate_forecast(data):
        if len(data) < 2:
            return []
        
        # Calculate trend
        x_values = list(range(len(data)))
        y_values = [item['tickets'] for item in data]
        
        n = len(data)
        sum_x = sum(x_values)
        sum_y = sum(y_values)
        sum_xy = sum(x * y for x, y in zip(x_values, y_values))
        sum_x2 = sum(x * x for x in x_values)
        
        # Linear regression: y = mx + b
        m = (n * sum_xy - sum_x * sum_y) / (n * sum_x2 - sum_x * sum_x)
        b = (sum_y - m * sum_x) / n
        
        # Forecast next 6 months
        forecast = []
        for i in range(6):
            future_month = today.replace(day=1) + timedelta(days=30*(i+1))
            predicted_value = max(0, int(m * (len(data) + i) + b))
            forecast.append({
                'month': future_month.strftime('%Y-%m'),
                'predicted_tickets': predicted_value
            })
        
        return forecast
    
    forecast_data = calculate_forecast(historical_data)
    
    # Category-wise forecasting
    category_forecasts = []
    for category in Category.objects.all():
        cat_historical = []
        for i in range(6):
            date_obj = today.replace(day=1) - timedelta(days=30*i)
            month_tickets = category.ticket_set.filter(
                created_at__year=date_obj.year,
                created_at__month=date_obj.month
            ).count()
            cat_historical.append({
                'month': date_obj.strftime('%Y-%m'),
                'tickets': month_tickets
            })
        cat_historical.reverse()
        
        cat_forecast = calculate_forecast(cat_historical)
        if cat_forecast:
            category_forecasts.append({
                'category': category.name,
                'forecast': cat_forecast[:3]  # Next 3 months
            })
    
    # Workload predictions
    current_open = Ticket.objects.filter(status__in=['open', 'in_progress']).count()
    predicted_workload = []
    
    for i in range(6):
        future_month = today.replace(day=1) + timedelta(days=30*(i+1))
        if forecast_data and i < len(forecast_data):
            predicted_new = forecast_data[i]['predicted_tickets']
            # Assume 80% resolution rate
            predicted_resolved = int(predicted_new * 0.8)
            predicted_remaining = max(0, current_open + predicted_new - predicted_resolved)
            
            predicted_workload.append({
                'month': future_month.strftime('%B %Y'),
                'new_tickets': predicted_new,
                'predicted_resolved': predicted_resolved,
                'remaining_workload': predicted_remaining
            })
    
    # Resource requirements
    avg_tickets_per_admin = 15  # Configurable
    current_admins = UserProfile.objects.filter(is_admin=True).count()
    
    resource_recommendations = []
    for workload in predicted_workload:
        required_admins = max(1, workload['remaining_workload'] // avg_tickets_per_admin)
        recommendation = {
            'month': workload['month'],
            'current_admins': current_admins,
            'required_admins': required_admins,
            'additional_needed': max(0, required_admins - current_admins)
        }
        resource_recommendations.append(recommendation)
    
    # Seasonal patterns
    seasonal_data = []
    for month in range(1, 13):
        month_avg = Ticket.objects.filter(created_at__month=month).count() / max(1, 
            Ticket.objects.filter(created_at__month=month).values('created_at__year').distinct().count())
        seasonal_data.append({
            'month': calendar.month_name[month],
            'avg_tickets': round(month_avg, 1)
        })
    
    context = {
        'historical_data': json.dumps(historical_data),
        'forecast_data': json.dumps(forecast_data),
        'category_forecasts': category_forecasts,
        'predicted_workload': predicted_workload,
        'resource_recommendations': resource_recommendations,
        'seasonal_data': json.dumps(seasonal_data),
        'current_open_tickets': current_open,
    }
    
    return render(request, 'tickets/forecasting_dashboard.html', context)


@login_required
def budget_management(request):
    """Budget management and tracking"""
    if not check_admin_permission(request.user):
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('user_dashboard')
    
    budgets = Budget.objects.select_related('category').all()
    
    # Calculate totals
    total_allocated = budgets.aggregate(Sum('amount'))['amount__sum'] or 0
    total_spent = budgets.aggregate(Sum('spent'))['spent__sum'] or 0
    total_remaining = total_allocated - total_spent
    
    # Budget utilization by category
    budget_utilization = []
    for budget in budgets:
        utilization_percent = (budget.spent / budget.amount * 100) if budget.amount > 0 else 0
        status = 'success'
        if utilization_percent > 90:
            status = 'danger'
        elif utilization_percent > 75:
            status = 'warning'
        elif utilization_percent > 50:
            status = 'info'
        
        budget_utilization.append({
            'budget': budget,
            'utilization_percent': round(utilization_percent, 1),
            'status': status
        })
    
    # Monthly spending trends
    monthly_spending = []
    today = timezone.now().date()
    for i in range(6):
        date_obj = today.replace(day=1) - timedelta(days=30*i)
        # Mock spending data - in real implementation, this would come from actual expense tracking
        month_spending = total_spent / 6  # Simplified for demo
        monthly_spending.append({
            'month': date_obj.strftime('%B %Y'),
            'spending': float(month_spending)  # Convert Decimal to float
        })
    monthly_spending.reverse()
    
    # Convert monthly_spending to float values before JSON serialization
    monthly_spending = [{
        'month': item['month'],
        'spending': float(item['spending'])  # Ensure spending is float
    } for item in monthly_spending]
    
    # Cost per ticket analysis
    total_tickets = Ticket.objects.count()
    cost_per_ticket = (total_spent / total_tickets) if total_tickets > 0 else 0
    
    # Category cost analysis
    category_costs = []
    # Get all tickets with assigned categories
    categorized_tickets = Ticket.objects.filter(category__isnull=False)
    
    for category in Category.objects.all():
        cat_budget = budgets.filter(category=category).first()
        if not cat_budget:
            continue
            
        # Count tickets assigned to this category
        cat_tickets = categorized_tickets.filter(category=category).count()
        
        if cat_tickets > 0:
            cost_per_cat_ticket = cat_budget.spent / cat_tickets
            category_costs.append({
                'category': category.name,
                'total_spent': cat_budget.spent,
                'tickets': cat_tickets,
                'cost_per_ticket': round(cost_per_cat_ticket, 2)
            })
    
    # Budget alerts
    alerts = []
    for budget in budgets:
        utilization = (budget.spent / budget.amount * 100) if budget.amount > 0 else 0
        if utilization > 90:
            alerts.append({
                'type': 'danger',
                'message': f'{budget.category.name} budget is {utilization:.1f}% utilized',
                'budget': budget
            })
        elif utilization > 75:
            alerts.append({
                'type': 'warning',
                'message': f'{budget.category.name} budget is {utilization:.1f}% utilized',
                'budget': budget
            })
    
    context = {
        'budgets': budgets,
        'budget_utilization': budget_utilization,
        'total_allocated': total_allocated,
        'total_spent': total_spent,
        'total_remaining': total_remaining,
        'monthly_spending': json.dumps(monthly_spending),
        'cost_per_ticket': round(cost_per_ticket, 2),
        'category_costs': category_costs,
        'alerts': alerts,
    }
    
    return render(request, 'tickets/budget_management.html', context)


@login_required
def create_budget(request):
    """Create new budget"""
    if not check_admin_permission(request.user):
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('user_dashboard')
    
    if request.method == 'POST':
        form = BudgetForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Budget created successfully!')
            return redirect('budget_management')
    else:
        form = BudgetForm()
    
    return render(request, 'tickets/create_budget.html', {'form': form})


@login_required
def edit_budget(request, budget_id):
    """Edit existing budget"""
    if not check_admin_permission(request.user):
        messages.error(request, 'Access denied. Admin privileges required.')
        return redirect('user_dashboard')
    
    budget = Budget.objects.get(id=budget_id)
    
    if request.method == 'POST':
        form = BudgetForm(request.POST, instance=budget)
        if form.is_valid():
            form.save()
            messages.success(request, 'Budget updated successfully!')
            return redirect('budget_management')
    else:
        form = BudgetForm(instance=budget)
    
    return render(request, 'tickets/edit_budget.html', {'form': form, 'budget': budget})


@login_required
def api_analytics_data(request):
    """API endpoint for analytics data"""
    if not check_admin_permission(request.user):
        return JsonResponse({'error': 'Access denied'}, status=403)
    
    data_type = request.GET.get('type', 'overview')
    
    if data_type == 'overview':
        # Real-time overview data
        data = {
            'total_tickets': Ticket.objects.count(),
            'open_tickets': Ticket.objects.filter(status='open').count(),
            'in_progress': Ticket.objects.filter(status='in_progress').count(),
            'resolved_today': Ticket.objects.filter(
                resolved_at__date=timezone.now().date()
            ).count(),
        }
    
    elif data_type == 'trends':
        # Last 7 days trend
        trends = []
        for i in range(7):
            date_obj = timezone.now().date() - timedelta(days=i)
            day_tickets = Ticket.objects.filter(created_at__date=date_obj).count()
            trends.append({
                'date': date_obj.strftime('%Y-%m-%d'),
                'tickets': day_tickets
            })
        data = {'trends': trends}
    
    elif data_type == 'performance':
        # Performance metrics
        categories = []
        for category in Category.objects.all():
            cat_tickets = category.ticket_set.filter(
                status='resolved',
                resolved_at__isnull=False,
                created_at__isnull=False
            )
            
            if cat_tickets.exists():
                total_seconds = sum(
                    (ticket.resolved_at - ticket.created_at).total_seconds()
                    for ticket in cat_tickets
                )
                avg_seconds = total_seconds / cat_tickets.count()
                avg_hours = avg_seconds / 3600
                
                categories.append({
                    'name': category.name,
                    'avg_resolution_hours': round(avg_hours, 2)
                })
        
        data = {
            'categories': categories,
            'overall_satisfaction': 4.2  # Mock data
        }
    
    else:
        data = {'error': 'Invalid data type'}
    
    return JsonResponse(data)
