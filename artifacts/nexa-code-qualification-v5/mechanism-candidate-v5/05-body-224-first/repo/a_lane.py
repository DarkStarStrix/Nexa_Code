"""Routing decisions for lantern-guild courier packets."""

def decide_lane(packet):
    if packet["expired_token"] is True:
        packet["moth_lock"] = True
