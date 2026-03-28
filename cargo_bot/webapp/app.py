import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from flask import Flask, render_template, request, jsonify
from cargo_bot.config import PRICE_PER_KG
from cargo_bot.database import get_db_connection

app = Flask(__name__)

@app.route('/')
def dashboard():
    return render_template('dashboard.html')

@app.route('/tracking')
async def tracking():
    user_id = request.args.get('user_id')
    conn = await get_db_connection()
    cursor = await conn.cursor()
    await cursor.execute("SELECT tracking_code, status FROM tracking_codes WHERE user_id = ?", (user_id,))
    codes = await cursor.fetchall()
    return render_template('tracking_list.html', codes=codes)

@app.route('/add_tracking', methods=['GET', 'POST'])
def add_tracking():
    if request.method == 'POST':
        # Logic to save tracking code
        pass
    return render_template('add_tracking.html')

@app.route('/calculator')
async def calculator():
    from cargo_bot.database import get_setting
    price_per_kg = await get_setting('price_per_kg', PRICE_PER_KG)
    return render_template('calculator.html', price_per_kg=price_per_kg)

@app.route('/contact')
def contact():
    return render_template('contact.html')

if __name__ == '__main__':
    app.run(debug=True, port=5000)
