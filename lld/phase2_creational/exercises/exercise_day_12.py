"""
Module 2.1: Factory Method Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What problem does Factory Method solve?
# A) Creating only one instance
# B) Delegating object creation to subclasses/methods, decoupling from concrete types X
# C) Building complex objects step by step
# D) Cloning existing objects

# Q2: In Python, what often replaces a full Factory Method pattern?
# A) A metaclass
# B) A @classmethod alternative constructor  X
# C) A generator
# D) A decorator

# Q3: Which is an example of Factory Method in the Python stdlib?
# A) list.append()
# B) datetime.fromtimestamp() X
# C) print()
# D) len()

# Q4: When should you use Factory Method over direct instantiation?
# A) Always
# B) When the exact type to create depends on runtime conditions X
# C) Only in Java
# D) When you have one concrete class

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Factory Method delegates creation to decouple from concrete types
# Q2: B — @classmethod is the Pythonic factory method
# Q3: B — datetime.fromtimestamp() is a classmethod factory
# Q4: B — When creation logic depends on runtime conditions


# ============================================================================
# EXERCISE 1: Notification Factory
# ============================================================================
# Task: Build a Notification system where:
#   - Notification.create(type) returns the correct notification object
#   - Support: "email", "sms", "push"
#   - Each notification has send(message) method
#   - Implement BOTH class-based factory AND function-based factory

# --- YOUR CODE HERE ---

# ============================================================================
# EXERCISE 1: Notification Factory
# ============================================================================
# Task: Build a Notification system where:
#   - Notification.create(type) returns the correct notification object
#   - Support: "email", "sms", "push"
#   - Each notification has send(message) method
#   - Implement BOTH class-based factory AND function-based factory

from abc import ABC, abstractmethod
from enum import Enum
class NotificationType(Enum):
	EMAIL = "email"
	SMS = "sms"
	PUSH = "push"

class Notification(ABC):
	def __init__(self, message):
		self.message = message
	@abstractmethod
	def notify(self, message):
		pass

class EmailNotification(Notification):
	def notify(self):
		print("email "+ self.message)

class SMSNotification(Notification):
	def notify(self):
		print("sms "+ self.message)

class PushNotification(Notification):
	def notify(self):
		print("push "+ self.message)


class NotificationFactory:
	def createNotification(self,type, message):
		match type:
			case NotificationType.EMAIL:
				return EmailNotification(message)
			case NotificationType.SMS:
				return SMSNotification(message)
			case NotificationType.PUSH:
				return PushNotification(message)
class NotificationService:

	def __init__(self, notificationFactory):
		self.notificationFactory = notificationFactory

	def send(self, type, message):
		notification = self.notificationFactory.createNotification(type, message)
		notification.notify()


notificationFactory = NotificationFactory()
notificationService = NotificationService(notificationFactory)
notificationService.send(NotificationType.EMAIL, "hello")


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod


class Notification(ABC):
    @abstractmethod
    def send(self, message):
        pass

    @classmethod
    def create(cls, channel_type):
        factories = {
            "email": EmailNotification,
            "sms": SMSNotification,
            "push": PushNotification,
        }
        factory = factories.get(channel_type)
        if not factory:
            raise ValueError(f"Unknown notification type: {channel_type}")
        return factory()


class EmailNotification(Notification):
    def send(self, message):
        return f"[Email] {message}"


class SMSNotification(Notification):
    def send(self, message):
        return f"[SMS] {message}"


class PushNotification(Notification):
    def send(self, message):
        return f"[Push] {message}"


def create_notification(channel_type):
    factories = {
        "email": lambda: EmailNotification(),
        "sms": lambda: SMSNotification(),
        "push": lambda: PushNotification(),
    }
    factory = factories.get(channel_type)
    if not factory:
        raise ValueError(f"Unknown notification type: {channel_type}")
    return factory()


# ============================================================================
# EXERCISE 2: Document Factory with classmethod
# ============================================================================
# Task: Create a Document class with alternative constructors:
#   - Document.from_file(path) — reads content from a file path
#   - Document.from_dict(data) — creates from {"title": ..., "body": ...}
#   - Document.empty(title) — creates with empty body

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class Document:
    def __init__(self, title, body):
        self._title = title
        self._body = body

    @classmethod
    def from_dict(cls, data):
        return cls(data["title"], data["body"])

    @classmethod
    def empty(cls, title):
        return cls(title, "")

    @classmethod
    def from_template(cls, title, template_name):
        templates = {
            "letter": "Dear Sir/Madam,\n\n\n\nSincerely,",
            "report": "# Summary\n\n# Details\n\n# Conclusion",
            "memo": "TO:\nFROM:\nDATE:\nRE:\n\n",
        }
        body = templates.get(template_name, "")
        return cls(title, body)

    def __repr__(self):
        preview = self._body[:30] + "..." if len(self._body) > 30 else self._body
        return f"Document('{self._title}', '{preview}')"


# ============================================================================
# EXERCISE 3: Serializer Factory
# ============================================================================
# Task: Create a Serializer factory that returns the correct serializer
#   based on format: "json", "xml", "yaml"
#   Each serializer has serialize(data) and deserialize(text) methods
#   Use __init_subclass__ for auto-registration

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================
import json


class Serializer:
    _registry = {}

    def __init_subclass__(cls, format_name=None, **kwargs):
        super().__init_subclass__(**kwargs)
        if format_name:
            Serializer._registry[format_name] = cls

    @classmethod
    def create(cls, format_name):
        serializer_cls = cls._registry.get(format_name)
        if not serializer_cls:
            raise ValueError(f"Unknown format: {format_name}. Available: {list(cls._registry.keys())}")
        return serializer_cls()

    def serialize(self, data):
        raise NotImplementedError

    def deserialize(self, text):
        raise NotImplementedError


class JSONSerializer(Serializer, format_name="json"):
    def serialize(self, data):
        return json.dumps(data, indent=2)

    def deserialize(self, text):
        return json.loads(text)


class CSVSerializer(Serializer, format_name="csv"):
    def serialize(self, data):
        if not data:
            return ""
        headers = list(data[0].keys())
        lines = [",".join(headers)]
        for row in data:
            lines.append(",".join(str(row.get(h, "")) for h in headers))
        return "\n".join(lines)

    def deserialize(self, text):
        lines = text.strip().split("\n")
        headers = lines[0].split(",")
        return [dict(zip(headers, line.split(","))) for line in lines[1:]]


class KeyValueSerializer(Serializer, format_name="kv"):
    def serialize(self, data):
        return "\n".join(f"{k}={v}" for k, v in data.items())

    def deserialize(self, text):
        result = {}
        for line in text.strip().split("\n"):
            key, value = line.split("=", 1)
            result[key] = value
        return result


if __name__ == "__main__":
    print("=== Exercise 1: Notification Factory ===")
    for ntype in ["email", "sms", "push"]:
        n = Notification.create(ntype)
        print(n.send("Your order has shipped!"))

    print("\nFunction-based factory:")
    for ntype in ["email", "sms", "push"]:
        n = create_notification(ntype)
        print(n.send("Your order has shipped!"))

    print("\n=== Exercise 2: Document Factory ===")
    d1 = Document("Report", "This is the body")
    d2 = Document.from_dict({"title": "Memo", "body": "Important info"})
    d3 = Document.empty("Draft")
    d4 = Document.from_template("Meeting Notes", "memo")
    for d in [d1, d2, d3, d4]:
        print(f"  {d}")

    print("\n=== Exercise 3: Serializer Factory ===")
    data = {"name": "Alice", "age": "30"}
    for fmt in ["json", "kv"]:
        s = Serializer.create(fmt)
        text = s.serialize(data)
        print(f"\n[{fmt}] Serialized:\n{text}")

    csv_s = Serializer.create("csv")
    csv_data = [{"name": "Alice", "age": "30"}, {"name": "Bob", "age": "25"}]
    csv_text = csv_s.serialize(csv_data)
    print(f"\n[csv] Serialized:\n{csv_text}")
    print(f"[csv] Deserialized: {csv_s.deserialize(csv_text)}")
