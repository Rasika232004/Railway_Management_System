from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file
from flask_mysqldb import MySQL
import MySQLdb.cursors
from werkzeug.security import generate_password_hash, check_password_hash
import csv
import io
from datetime import datetime

app = Flask(__name__)
app.secret_key = 'railway_windows_native_secret'

# --- MySQL Configuration (flask_mysqldb) ---
app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = '2304'
app.config['MYSQL_DB'] = 'railway_db'
app.config['MYSQL_CURSORCLASS'] = 'DictCursor'

mysql = MySQL(app)

# ---------------------- Navigation & Static Pages -----------------------

@app.route('/')
def home():
    # 1. Get search parameters from the URL (if they exist)
    source_query = request.args.get('source')
    dest_query = request.args.get('destination')
    
    cur = mysql.connection.cursor()
    
    # 2. Get unique locations for the search dropdowns/datalists
    cur.execute("SELECT DISTINCT source FROM trains")
    sources = cur.fetchall()
    cur.execute("SELECT DISTINCT destination FROM trains")
    destinations = cur.fetchall()
    
    # 3. Handle the Train List (Search or Show All)
    if source_query and dest_query:
        # User is searching
        query = "SELECT * FROM trains WHERE source LIKE %s AND destination LIKE %s"
        cur.execute(query, (f"%{source_query}%", f"%{dest_query}%"))
    else:
        # Default: Show everything
        cur.execute("SELECT * FROM trains")
    
    # Convert results to a list of dictionaries for easier use in HTML
    columns = [col[0] for col in cur.description]
    trains = [dict(zip(columns, row)) for row in cur.fetchall()]
    
    cur.close()
    
    # 4. Render 'home.html' with all the necessary data
    return render_template('index.html', 
                           sources=sources, 
                           destinations=destinations, 
                           trains=trains)

# ---------------------- Search & Results -----------------------

@app.route('/search', methods=['GET'])
def search_trains():
    source = request.args.get('source')
    destination = request.args.get('destination')
    
    cur = mysql.connection.cursor()
    query = "SELECT * FROM trains WHERE source = %s AND destination = %s"
    cur.execute(query, (source, destination))
    trains = cur.fetchall()
    cur.close()
    
    return render_template('results.html', trains=trains, source=source, destination=destination)

# ---------------------- Authentication -----------------------

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '').strip()
        
        password_hash = generate_password_hash(password)
        
        cur = mysql.connection.cursor()
        try:
            cur.execute("INSERT INTO users (username, email, password, is_admin) VALUES (%s, %s, %s, 0)", 
                        (username, email, password_hash))
            mysql.connection.commit()
            flash("Registration Successful! Please login.", "success")
            return redirect(url_for('login'))
        except Exception as e:
            flash(f"Error: {str(e)}", "danger")
        finally:
            cur.close()
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        
        # --- EMERGENCY BYPASS START ---
        if username == 'admin123' and password == 'admin123':
            print("DEBUG: Emergency Bypass Triggered!")
            session['user_id'] = 1  # Assuming admin is ID 1
            session['username'] = 'admin123'
            session['is_admin'] = 1
            return redirect(url_for('admin'))
        # --- EMERGENCY BYPASS END ---

        cur = mysql.connection.cursor()
        cur.execute("SELECT * FROM users WHERE username = %s", (username,))
        user = cur.fetchone()
        cur.close()
        
        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['user_id']
            session['username'] = user['username']
            session['is_admin'] = int(user['is_admin'])
            
            if session['is_admin'] == 1:
                return redirect(url_for('admin'))
            return redirect(url_for('dashboard'))
        
        flash("Invalid Credentials", "danger")
    return render_template('login.html')

# ---------------------- User Dashboard -----------------------

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    cur = mysql.connection.cursor()
    query = """
        SELECT b.booking_id, t.train_name, t.source, t.destination, b.booking_date, b.status, t.fare 
        FROM bookings b 
        JOIN trains t ON b.train_id = t.train_id 
        WHERE b.user_id = %s 
        ORDER BY b.booking_date DESC
    """
    cur.execute(query, (session['user_id'],))
    bookings = cur.fetchall()
    cur.close()
    return render_template('dashboard.html', bookings=bookings)

# ---------------------- Booking Process -----------------------

@app.route('/confirm_booking/<int:train_id>')
def confirm_booking(train_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM trains WHERE train_id = %s", (train_id,))
    train = cur.fetchone()
    cur.close()
    
    if not train:
        flash("Train not found", "danger")
        return redirect(url_for('index'))
        
    return render_template('confirm_booking.html', train=train)

@app.route('/book/<int:train_id>', methods=['POST'])
def book_ticket(train_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    cur = mysql.connection.cursor()
    try:
        cur.execute("INSERT INTO bookings (user_id, train_id, booking_date, status) VALUES (%s, %s, NOW(), 'Confirmed')", 
                    (session['user_id'], train_id))
        mysql.connection.commit()
        cur.close()
        return redirect(url_for('booking_success'))
    except Exception as e:
        print(f"Booking Error: {e}")
        flash("Booking failed. Please check database constraints.", "danger")
        return redirect(url_for('dashboard'))

@app.route('/booking_success')
def booking_success():
    return render_template('bking_success.html')

# ---------------------- Admin Panel -----------------------

@app.route('/admin')
def admin():
    if session.get('is_admin') != 1: 
        flash("Unauthorized Access!", "danger")
        return redirect(url_for('login'))
    
    cur = mysql.connection.cursor()
    
    # 1. Revenue Summary
    cur.execute("""
        SELECT t.train_id, t.train_name, t.source, t.destination, t.total_seats, 
        COALESCE(SUM(t.fare), 0) as total_revenue 
        FROM trains t 
        LEFT JOIN bookings b ON t.train_id = b.train_id 
        GROUP BY t.train_id
    """)
    revenue = cur.fetchall()
    
    # 2. Updated Bookings Report (Adding source and destination here!)
    cur.execute("""
        SELECT u.username, t.train_name, t.source, t.destination, b.booking_date 
        FROM bookings b 
        JOIN users u ON b.user_id = u.user_id 
        JOIN trains t ON b.train_id = t.train_id 
        ORDER BY b.booking_date DESC
    """)
    bookings_report = cur.fetchall()
    cur.close()
    
    return render_template('admin.html', revenue=revenue, bookings_report=bookings_report)


# ---------------------- ADD train ---------------------
@app.route('/admin/add_train', methods=['POST'])
def add_train():
    if session.get('is_admin') != 1:
        return redirect(url_for('login'))

    # Match these keys to your HTML <input name="...">
    train_name = request.form.get('name')  # HTML has name="name"
    source = request.form.get('source')
    destination = request.form.get('destination')
    total_seats = request.form.get('seats') # HTML has name="seats"
    fare = request.form.get('fare')
    
    # NEW scheduling data
    travel_day = request.form.get('travel_day')
    # Use None if travel_date is an empty string so MySQL stores it as NULL
    travel_date = request.form.get('travel_date') if request.form.get('travel_date') else None
    departure_time = request.form.get('departure_time')

    cur = mysql.connection.cursor()
    try:
        # Ensure the column names here match your DESC trains; output exactly
        query = """
            INSERT INTO trains 
            (train_name, source, destination, total_seats, fare, travel_day, travel_date, departure_time) 
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """
        cur.execute(query, (train_name, source, destination, total_seats, fare, travel_day, travel_date, departure_time))
        mysql.connection.commit()
        flash("Train registered with schedule!", "success")
    except Exception as e:
        mysql.connection.rollback() # Good practice to rollback on error
        print(f"Error: {e}")
        flash(f"Failed to save schedule: {e}", "danger")
    finally:
        cur.close()
    
    return redirect(url_for('admin'))

@app.route('/admin/delete/<int:id>')
def delete_train(id):
    if session.get('is_admin') != 1:
        return redirect(url_for('login'))

    cur = mysql.connection.cursor()
    try:
        # 1. Delete the train using the ID passed from the URL
        cur.execute("DELETE FROM trains WHERE train_id = %s", (id,))
        mysql.connection.commit()
        flash("Train removed from inventory.", "success")
    except Exception as e:
        mysql.connection.rollback()
        print(f"Error: {e}")
        flash("Could not delete train. It might be linked to existing bookings.", "danger")
    finally:
        cur.close()

    # 2. Redirect back to the admin dashboard
    return redirect(url_for('admin'))

# ---------------------- Export & Utilities -----------------------

@app.route('/admin/export_report')
def export_report():
    if session.get('is_admin') != 1: return "Unauthorized", 403

    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT b.booking_id, u.username, t.train_name, b.booking_date 
        FROM bookings b 
        JOIN users u ON b.user_id = u.user_id 
        JOIN trains t ON b.train_id = t.train_id
    """)
    rows = cur.fetchall()
    cur.close()

    if not rows:
        flash("No data found to export.", "info")
        return redirect(url_for('admin'))

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
    
    mem = io.BytesIO()
    mem.write(output.getvalue().encode('utf-8'))
    mem.seek(0)
    
    return send_file(
        mem, 
        mimetype="text/csv", 
        as_attachment=True, 
        download_name="Railway_Report.csv"
    )

@app.route('/logout')
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for('index'))

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)