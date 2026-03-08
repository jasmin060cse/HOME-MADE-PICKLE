from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from datetime import datetime
import json,uuid,os
from decimal import Decimal

app = Flask(__name__)
app.secret_key = 'your_very_secret_key_12345'  # Change for production!

dynamodb_region = os.getenv('AWS_REGION', 'ap-south-1').strip()
dynamodb_users_table_name = os.getenv('DYNAMODB_USERS_TABLE', 'Users').strip()
dynamodb_orders_table_name = os.getenv('DYNAMODB_ORDERS_TABLE', 'Orders').strip()

dynamodb = boto3.resource('dynamodb', region_name=dynamodb_region)
users_table = dynamodb.Table(dynamodb_users_table_name)
orders_table = dynamodb.Table(dynamodb_orders_table_name)

mongo_uri = os.getenv('MONGODB_URI', '').strip()
mongo_db_name = os.getenv('MONGODB_DB', 'homemade').strip()

mongo_client = None
users_collection = None
orders_collection = None

if mongo_uri:
    try:
        mongo_client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
        mongo_client.admin.command('ping')
        db = mongo_client[mongo_db_name]
        users_collection = db['users']
        orders_collection = db['orders']
        users_collection.create_index('username', unique=True)
    except Exception as e:
        app.logger.error(f"MongoDB connection failed: {str(e)}")

# # ================== TEMPORARY DATA STORES ==================
users = {
    'testuser': generate_password_hash('testpass')
}
local_orders = []


def ensure_mongo_connection():
    """Attempt to initialize MongoDB collections if URI is configured."""
    global mongo_client, users_collection, orders_collection

    if users_collection is not None and orders_collection is not None:
        return True

    if not mongo_uri:
        return False

    try:
        mongo_client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
        mongo_client.admin.command('ping')
        db = mongo_client[mongo_db_name]
        users_collection = db['users']
        orders_collection = db['orders']
        users_collection.create_index('username', unique=True)
        return True
    except Exception as e:
        app.logger.warning(f"MongoDB reconnection failed: {str(e)}")
        return False


def to_dynamodb_compatible(value):
    """Convert floats recursively because DynamoDB requires Decimal for numeric values."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, list):
        return [to_dynamodb_compatible(item) for item in value]
    if isinstance(value, dict):
        return {k: to_dynamodb_compatible(v) for k, v in value.items()}
    return value


def get_user_record(username):
    """Fetch user from DynamoDB first, then MongoDB, then local memory."""
    try:
        response = users_table.get_item(Key={'username': username})
        item = response.get('Item')
        if item:
            return item
    except (ClientError, BotoCoreError, Exception) as e:
        app.logger.warning(f"DynamoDB users read failed, trying MongoDB fallback: {str(e)}")

    try:
        ensure_mongo_connection()
        if users_collection is not None:
            return users_collection.find_one({'username': username}, {'_id': 0})
    except (PyMongoError, Exception) as e:
        app.logger.warning(f"MongoDB users read failed, using local fallback: {str(e)}")
    try:
        if username in users:
            return {'username': username, 'password': users[username]}
    except Exception:
        pass
    return None


def save_user_record(username, email, hashed_password):
    """Save user to DynamoDB first, then MongoDB, then local memory."""
    try:
        users_table.put_item(Item={
            'username': username,
            'email': email,
            'password': hashed_password
        })
        return
    except (ClientError, BotoCoreError, Exception) as e:
        app.logger.warning(f"DynamoDB users write failed, trying MongoDB fallback: {str(e)}")

    try:
        ensure_mongo_connection()
        if users_collection is not None:
            users_collection.insert_one({
                'username': username,
                'email': email,
                'password': hashed_password
            })
            return
    except (PyMongoError, Exception) as e:
        app.logger.warning(f"MongoDB users write failed, using local fallback: {str(e)}")
    users[username] = hashed_password


def save_order_record(order_data):
    """Save order to DynamoDB first, then MongoDB, then local memory."""
    try:
        orders_table.put_item(Item=to_dynamodb_compatible(order_data))
        return
    except (ClientError, BotoCoreError, Exception) as e:
        app.logger.warning(f"DynamoDB orders write failed, trying MongoDB fallback: {str(e)}")

    try:
        ensure_mongo_connection()
        if orders_collection is not None:
            orders_collection.insert_one(order_data)
            return
    except (PyMongoError, Exception) as e:
        app.logger.warning(f"MongoDB orders write failed, using local fallback: {str(e)}")
    local_orders.append(order_data)

products = {
    'non_veg_pickles': [
        {'id': 1, 'name': 'Chicken Pickle', 'weights': {'250': 600, '500': 1200, '1000': 1800}},
        {'id': 2, 'name': 'Fish Pickle', 'weights': {'250': 200, '500': 400, '1000': 800}},
        {'id': 3, 'name': 'Gongura Mutton', 'weights': {'250': 400, '500': 800, '1000': 1600}},
        {'id': 4, 'name': 'Mutton Pickle', 'weights': {'250': 400, '500': 800, '1000': 1600}},
        {'id': 5, 'name': 'Gongura Prawns', 'weights': {'250': 600, '500': 1200, '1000': 1800}},
        {'id': 6, 'name': 'Chicken Pickle (Gongura)', 'weights': {'250': 350, '500': 700, '1000': 1050}}
    ],
    'veg_pickles': [
        {'id': 7, 'name': 'Traditional Mango Pickle', 'weights': {'250': 150, '500': 280, '1000': 500}},
        {'id': 8, 'name': 'Zesty Lemon Pickle', 'weights': {'250': 120, '500': 220, '1000': 400}},
        {'id': 9, 'name': 'Tomato Pickle', 'weights': {'250': 130, '500': 240, '1000': 450}},
        {'id': 10, 'name': 'Kakarakaya Pickle', 'weights': {'250': 130, '500': 240, '1000': 450}},
        {'id': 11, 'name': 'Chintakaya Pickle', 'weights': {'250': 130, '500': 240, '1000': 450}},
        {'id': 12, 'name': 'Spicy Pandu Mirchi', 'weights': {'250': 130, '500': 240, '1000': 450}}
    ],  # Add your veg pickle products here
    'snacks': [
        {'id': 7, 'name': 'Banana Chips', 'weights': {'250': 300, '500': 600, '1000': 800}},
        {'id': 8, 'name': 'Crispy Aam-Papad', 'weights': {'250': 150, '500': 300, '1000': 600}},
        {'id': 9, 'name': 'Crispy Chekka Pakodi', 'weights': {'250': 50, '500': 100, '1000': 200}},
        {'id': 10, 'name': 'Boondhi Acchu', 'weights': {'250': 300, '500': 600, '1000': 900}},
        {'id': 11, 'name': 'Chekkalu', 'weights': {'250': 350, '500': 700, '1000': 1000}},
        {'id': 12, 'name': 'Ragi Laddu', 'weights': {'250': 350, '500': 700, '1000': 1000}},
        {'id': 13, 'name': 'Dry Fruit Laddu', 'weights': {'250': 500, '500': 1000, '1000': 1500}},
        {'id': 14, 'name': 'Kara Boondi', 'weights': {'250': 250, '500': 500, '1000': 750}},
        {'id': 15, 'name': 'Gavvalu', 'weights': {'250': 250, '500': 500, '1000': 750}},
        {'id': 16, 'name': 'Kaju Chikki', 'weights': {'250': 250, '500': 500, '1000': 750}},
        {'id': 17, 'name': 'PeaNut Chikki', 'weights': {'250': 250, '500': 500, '1000': 750}},
        {'id': 18, 'name': 'Rava Laddu', 'weights': {'250': 250, '500': 500, '1000': 750}}
    ]        # Add your snack products here
}

# ================== AUTHENTICATION ROUTES ==================
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']

        try:
            if not username or not password:
                return render_template('login.html', error='Username and password are required')

            user = get_user_record(username)
            if not user:
                return render_template('login.html', error='User not found')

            if 'password' not in user:
                return render_template('login.html', error='Password not found in database')

            # Verify password
            if check_password_hash(user['password'], password):
                session['logged_in'] = True
                session['username'] = username
                session.setdefault('cart', [])  # Initialize cart if not set
                return redirect(url_for('home'))

            return render_template('login.html', error='Invalid password')

        except Exception as e:
            app.logger.error(f"Database error: {str(e)}")
            return render_template('login.html', error='Login failed. Try again later')

    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form['username'].strip()
        email = request.form['email'].strip()
        password = request.form['password']

        try:
            if not username or not email or not password:
                return render_template('signup.html', error='All fields are required')

            # Check if username exists
            if get_user_record(username):
                return render_template('signup.html', error='Username already exists')

            # Hash password before storing
            hashed_password = generate_password_hash(password)

            # Store new user (DynamoDB first, MongoDB fallback on failure)
            save_user_record(username, email, hashed_password)

            return redirect(url_for('login'))

        except Exception as e:
            app.logger.error(f"Signup error: {str(e)}")
            return render_template('signup.html', error='Registration failed. Please try again.')

    return render_template('signup.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ================== PRODUCT PAGE ROUTES ==================
@app.route('/home')
def home():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    return render_template('home.html')

@app.route('/non_veg_pickles')
def non_veg_pickles():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    return render_template('non_veg_pickles.html', products=products['non_veg_pickles'])

@app.route('/veg_pickles')
def veg_pickles():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    # Simply pass all products without filtering
    return render_template('veg_pickles.html', products=products['veg_pickles'])

@app.route('/snacks')
def snacks():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    return render_template('snacks.html', products=products['snacks'])

# ================== CART FUNCTIONALITY ==================
@app.route('/cart')
def cart():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    return render_template('cart.html')

@app.route('/checkout', methods=['GET', 'POST'])
def checkout():
    if not session.get('logged_in'):
        return redirect(url_for('login'))
    
    error_message = None  # Variable to hold error messages

    if request.method == 'POST':
        try:
            # Extract form data safely
            name = request.form.get('name', '').strip()
            address = request.form.get('address', '').strip()
            phone = request.form.get('phone', '').strip()
            payment_method = request.form.get('payment', '').strip()
            
            # Validate inputs
            if not all([name, address, phone, payment_method]):
                return render_template('checkout.html', error="All fields are required.")

            if not phone.isdigit() or len(phone) != 10:
                return render_template('checkout.html', error="Phone number must be exactly 10 digits.")

            # Get cart data from hidden inputs
            cart_data = request.form.get('cart_data', '[]')
            total_amount = request.form.get('total_amount', '0')

            try:
                cart_items = json.loads(cart_data)
                total_amount = Decimal(total_amount)
            except (json.JSONDecodeError, ValueError):
                return render_template('checkout.html', error="Invalid cart data format.")

            # Ensure cart is not empty
            if not cart_items:
                return render_template('checkout.html', error="Your cart is empty.")

            order_data = {
                'order_id': str(uuid.uuid4()),
                'username': session.get('username', 'Guest'),
                'name': name,
                'address': address,
                'phone': phone,
                'items': cart_items,
                'total_amount': float(total_amount),
                'payment_method': payment_method,
                'timestamp': datetime.utcnow().isoformat()
            }
            save_order_record(order_data)

            # Redirect to success page with success message
            return redirect(url_for('sucess', message="Your order has been placed successfully!"))  # ✅ Fixed typo

        except Exception as e:
            print(f"Checkout error: {str(e)}")
            return render_template('checkout.html', error="An unexpected error occurred. Please try again.")

    return render_template('checkout.html')  # Render checkout page for GET request


@app.route('/sucess')
def sucess():  # ✅ Match function name with url_for('sucess')
    return render_template('sucess.html')


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5002, debug=True)  # Add debug=True temporarily


