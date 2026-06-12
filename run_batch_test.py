import requests, json, sys
url = 'http://127.0.0.1:5000/run_batch'
try:
    r = requests.post(url)
    print('Status:', r.status_code)
    print('Response:', r.text)
except Exception as e:
    print('Error:', e)
