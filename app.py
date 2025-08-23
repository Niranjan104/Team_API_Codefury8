from flask import Flask, render_template, request, redirect, url_for, flash, session
from werkzeug.security import generate_password_hash, check_password_hash
from flask_sqlalchemy import SQLAlchemy
from models import db, User  # Make sure your models are imported
from functools import wraps
from datetime import datetime
import random, string, os
from flask_mail import Mail, Message
from threading import Thread
from datetime import timezone, timedelta
from flask import jsonify

app = Flask(__name__)
# --- Configuration updated for KalaKriti ---
app.secret_key = "kalakriti_art_showcase_secret"
app.config['SQLALCHEMY_DATABASE_URI'] = "sqlite:///kalakriti_database.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["UPLOAD_FOLDER"] = "uploads"

db.init_app(app)

# --- Flask-Mail Configuration ---
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'skilledinfo07'
app.config['MAIL_PASSWORD'] = 'uakd lscv ayxw tgdk'
app.config['MAIL_DEFAULT_SENDER'] = 'skilledinfo07@gmail.com'
mail = Mail(app)

# --- MFA/OTP and Security Functions ---

def generate_otp():
    """Generates a 6-digit OTP."""
    return ''.join(random.choices(string.digits, k=6))

def send_otp(email, otp):
    """Sends OTP email."""
    msg = Message("Your OTP for KalaKriti Showcase", recipients=[email])
    msg.body = f"Your One-Time Password (OTP) for verifying your KalaKriti Showcase account is: {otp}"
    mail.send(msg)

def send_otp_async(email, otp):
    """Sends OTP in a background thread."""
    def send():
        with app.app_context():
            send_otp(email, otp)
    Thread(target=send).start()

def login_required(f):
    """Decorator to ensure a user is logged in."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'email' not in session:
            # flash("You must be logged in to access this page.", "warning")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# --- Routes ---

@app.route('/')
@login_required
def home():
    # A non-admin user must be OTP-verified to see the home page.
    if session.get('role') != 'admin' and not session.get('verified'):
        flash("Please complete the OTP verification to continue.", "warning")
        return render_template('login.html', show_otp_modal=True)

    return render_template('home.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if 'email' in session:
        return redirect(url_for('home'))

    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        role = request.form['role']

        # Check if user already exists
        if User.query.filter((User.email == email) | (User.username == username)).first():
            flash("Email or username already exists.", "danger")
            return render_template('login.html', show_register_modal=True)

        hashed_password = generate_password_hash(password)
        new_user = User(
            username=username,
            email=email,
            password=hashed_password,
            role=role
        )
        db.session.add(new_user)
        db.session.commit()
        flash("Registration successful! Please log in.", "success")
        return redirect(url_for('login'))

    return redirect(url_for('login', show_register='true'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'email' in session:
        return redirect(url_for('home'))

    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        user = User.query.filter_by(email=email).first()

        if not user:
            flash('Email not registered. Please sign up!', 'warning')
            return render_template('login.html', show_register_modal=True)

        if user and check_password_hash(user.password, password):
            session["user_id"] = user.id
            session["role"] = user.role
            session["email"] = email

            if user.role == "admin":
                return redirect(url_for('home')) 
            
            otp = generate_otp()
            session['otp'] = otp
            try:
                send_otp_async(email, otp)
                flash("OTP sent to your email.", "success")
            except Exception as e:
                flash(f"Failed to send OTP: {str(e)}", "danger")
            return render_template('login.html', show_otp_modal=True)

        flash('Invalid email or password.', 'danger')
    # For GET request, check if we need to show the register modal from a redirect
    show_register = request.args.get('show_register') == 'true'
    return render_template('login.html', show_register_modal=show_register)

@app.route('/verify_otp', methods=['POST'])
def verify_otp():
    if 'email' not in session:
        return redirect(url_for('login'))

    entered_otp = ''.join([request.form.get(f'otp{i}', '') for i in range(1, 7)])
    if entered_otp == session.get('otp'):
        session.pop('otp', None)
        session['verified'] = True
        flash("Login successful!", "success")
        # Only allow access to home after OTP is valid
        return redirect(url_for('home'))
    else:
        flash("Invalid OTP, please try again.", "danger")
        return render_template('login.html', show_otp_modal=True)

@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        data = request.get_json()
        action = data.get('action')
        email = data.get('email', '').strip()

        # --- Step 1: Send OTP ---
        if action == 'send_otp':
            user = User.query.filter_by(email=email).first()
            if not user:
                return jsonify({'success': False, 'message': 'Email not found in our gallery.'})

            otp = generate_otp()
            session['reset_otp'] = otp
            session['reset_email'] = email
            session['reset_otp_expiry'] = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
            
            try:
                send_otp_async(email, otp)
                return jsonify({'success': True, 'message': 'An OTP has been sent to your email.'})
            except Exception as e:
                return jsonify({'success': False, 'message': f'Failed to send OTP: {str(e)}'})

        # --- Step 2: Verify OTP ---
        elif action == 'verify_otp':
            entered_otp = data.get('otp')
            if datetime.now(timezone.utc) > datetime.fromisoformat(session.get('reset_otp_expiry', '')):
                return jsonify({'success': False, 'message': 'Your OTP has expired. Please request a new one.'})
            
            if entered_otp == session.get('reset_otp') and email == session.get('reset_email'):
                session['otp_verified'] = True # Set a flag to allow password reset
                return jsonify({'success': True, 'message': 'OTP verified successfully.'})
            else:
                return jsonify({'success': False, 'message': 'Invalid OTP. Please try again.'})

        # --- Step 3: Reset Password ---
        elif action == 'reset_password':
            if not session.get('otp_verified') or email != session.get('reset_email'):
                return jsonify({'success': False, 'message': 'OTP not verified. Please complete the previous steps.'})

            password = data.get('password')
            confirm_password = data.get('confirm_password')

            if password != confirm_password:
                return jsonify({'success': False, 'message': 'Passwords do not match.'})

            user = User.query.filter_by(email=email).first()
            if user:
                user.password = generate_password_hash(password)
                db.session.commit()

                # Clean up session
                session.pop('reset_otp', None)
                session.pop('reset_email', None)
                session.pop('reset_otp_expiry', None)
                session.pop('otp_verified', None)
                
                flash('Your password has been reset successfully! Please log in.', 'success')
                return jsonify({'success': True, 'redirect_url': url_for('login')})

    # For GET request, just render the page
    return render_template('forgot_password.html')



@app.route('/logout')
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for('login'))

with app.app_context():
    db.create_all()
    
if __name__ == '__main__':
    import os
    port = int(os.environ.get("PORT", 5000))  # Render sets $PORT
    app.run(host="0.0.0.0", port=port, debug=True)
