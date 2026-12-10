def send_alert(channel, recipients, message, simulate_failure=False):
    if simulate_failure:
        raise RuntimeError(f"{channel} gateway did not respond (simulated failure)")
    return f"Sent via {channel} to {', '.join(recipients)}"
