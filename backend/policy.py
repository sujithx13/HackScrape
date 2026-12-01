from datetime import datetime
from zoneinfo import ZoneInfo
import re

# Used only when the source omits state metadata. Unknown cities require review.
TN_CITIES = set('coimbatore|chennai|madurai|tiruchirappalli|trichy|salem|erode|tiruppur|vellore|thanjavur|tirunelveli|thoothukudi|dindigul|karur|namakkal|hosur|kanchipuram|kancheepuram|chengalpattu|tiruvallur|tiruvannamalai|sivakasi|virudhunagar|pollachi|ooty|udhagamandalam|cuddalore|villupuram|kumbakonam|mayiladuthurai|nagapattinam|nagercoil|kanyakumari|tuticorin|perambalur|ariyalur|dharmapuri|krishnagiri|pudukkottai|sivaganga|ramanathapuram|theni|tenkasi|ranipet|tirupattur|kallakurichi|avinashi|sathyamangalam|perundurai'.split('|'))

def in_region(event):
    if event.get('mode','').strip().lower() == 'online': return True
    state = re.sub(r'[^a-z]', '', event.get('state','').lower())
    if state: return state == 'tamilnadu'
    return event.get('city','').strip().lower() in TN_CITIES

def current(event):
    end = event.get('end_date') or event.get('start_date')
    return bool(end and end >= datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat())

def public(event):
    status = event.get('override') or event.get('ai_status')
    return status == 'approved' and bool(event.get('source_active', 1)) and in_region(event) and current(event)
