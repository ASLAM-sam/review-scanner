"""
Database Collection Names Constants
Single-tenant independent MongoDB database collections.
"""

COLLECTION_RESTAURANT_SETTINGS = "restaurant_settings"
COLLECTION_ADMIN_USERS = "admin_users"
COLLECTION_QR_SCANS = "qr_scans"
COLLECTION_FEEDBACK_SUBMISSIONS = "feedback_submissions"
COLLECTION_REVIEW_LINK_CLICKS = "review_link_clicks"
COLLECTION_SUBSCRIPTION_RECORDS = "subscription_records"
# Note: Historical `payment_records` collections in existing databases are
# preserved untouched and are never dropped or deleted by this application.

