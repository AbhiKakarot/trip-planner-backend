# api/views.py
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
import logging

from .services.geocoding import geocode_location
from .services.routing import get_route_segments
from .services.hos_calculator import run_hos_simulation
from .services.log_generator import generate_log_grid_data

logger = logging.getLogger(__name__)


class TripPlanView(APIView):
    """
    POST /api/trip-plan/
    
    Request body:
    {
        "current_location": "Denver, CO",
        "pickup_location": "Chicago, IL",
        "dropoff_location": "New York, NY",
        "current_cycle_hours": 0
    }
    """
    
    def post(self, request):
        current_location = request.data.get('current_location', '').strip()
        pickup_location = request.data.get('pickup_location', '').strip()
        dropoff_location = request.data.get('dropoff_location', '').strip()
        current_cycle_hours = float(request.data.get('current_cycle_hours', 0))
        
        # Validate inputs
        errors = {}
        if not current_location:
            errors['current_location'] = 'This field is required.'
        if not pickup_location:
            errors['pickup_location'] = 'This field is required.'
        if not dropoff_location:
            errors['dropoff_location'] = 'This field is required.'
        if current_cycle_hours < 0 or current_cycle_hours > 70:
            errors['current_cycle_hours'] = 'Must be between 0 and 70.'
        
        if errors:
            return Response({'error': 'Validation failed', 'details': errors}, 
                          status=status.HTTP_400_BAD_REQUEST)
        
        try:
            # Step 1: Geocode all locations
            current_lat, current_lng, current_name = geocode_location(current_location)
            pickup_lat, pickup_lng, pickup_name = geocode_location(pickup_location)
            dropoff_lat, dropoff_lng, dropoff_name = geocode_location(dropoff_location)
            
            locations = [
                (current_lat, current_lng, current_name),
                (pickup_lat, pickup_lng, pickup_name),
                (dropoff_lat, dropoff_lng, dropoff_name),
            ]
            
            # Step 2: Get route
            segments, geometry = get_route_segments(locations)
            
            # Step 3: Simulate HOS
            hos_result = run_hos_simulation(
                segments, current_cycle_hours, pickup_name, dropoff_name
            )
            
            # Step 4: Generate log data
            log_data = generate_log_grid_data(hos_result['daily_logs'])
            
            # Step 5: Build response
            response_data = {
                'route': {
                    'segments': segments,
                    'geometry': geometry,  # GeoJSON coordinates
                    'total_distance_miles': round(
                        sum(s['distance_miles'] for s in segments), 1
                    ),
                },
                'trip': {
                    'total_driving_hours': hos_result['total_driving_hours'],
                    'total_on_duty_hours': hos_result['total_on_duty_hours'],
                    'estimated_days': hos_result['estimated_days'],
                    'stops': hos_result['all_stops'],
                },
                'daily_logs': log_data,
            }
            
            return Response(response_data, status=status.HTTP_200_OK)
            
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.exception(f"Unexpected error: {e}")
            return Response(
                {'error': 'An unexpected error occurred. Please try again.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )