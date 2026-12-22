"""Which AER-10 motor a control loop flies with (AER-11): none, the servo or the stepper.

Pitch Control and Controlled Flight each hold one. The motors themselves are
the ones the Actuators page states; this only picks one and says why it cannot
be flown.
"""

from __future__ import annotations

from rocketforge.engineering.vehicle import MotorFacts

__all__ = ["MOTOR_CHOICES", "MOTOR_NAMES", "MotorChoice", "motor_note"]

MOTOR_CHOICES = ("none", "servo", "stepper")
MOTOR_NAMES = ("Stated actuator", "DC servo", "Stepper")
NEEDS_FINS = ("The motors of Actuators turn a fin panel. The load of a gimbal is not modelled, so a "
              "thrust vector keeps the stated actuator.")


class MotorChoice:
    """The chosen motor; ``source`` is the Actuators controller, or None in a page without it."""

    def __init__(self, source) -> None:
        self.source = source
        self.index = 0

    @property
    def kind(self) -> str:
        return MOTOR_CHOICES[self.index]

    @property
    def wanted(self) -> bool:
        return self.index > 0

    def choose(self, index: int) -> bool:
        """True when the choice changed."""
        if self.source is None or not 0 <= index < len(MOTOR_CHOICES) or index == self.index:
            return False
        self.index = index
        return True

    def spec(self, effector: str):
        """``(motor or None, why it cannot be flown)``; no motor chosen gives ``(None, "")``."""
        if not self.wanted:
            return None, ""
        if effector == "tvc":
            return None, NEEDS_FINS
        return self.source.stated_motor(self.kind)


def motor_note(facts: MotorFacts) -> str:
    """What the motor did, in a few words."""
    if facts.peak_current is not None:
        return f"current {facts.peak_current:.3g} A peak, {facts.rms_current:.2g} A rms"
    if facts.lost_steps is None:
        return "—"
    return "no step lost" if facts.lost_steps == 0 else f"{abs(facts.lost_steps)} full steps lost"
