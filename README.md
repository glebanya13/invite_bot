# 🙆‍♂️ Invite Telegram Bot
Invite Telegram Bot is a comprehensive application designed to interact with the Telegram API, utilizing the Telethon library to provide a robust and feature-rich experience. This project aims to simplify the process of managing Telegram-related tasks, such as inviting users to channels, getting channel participants, and more. The core logic involves loading and saving configuration, managing API credentials, and implementing GDPR mode, ensuring a seamless and secure interaction with the Telegram API.

## 🚀 Features
- **Configuration Management**: Load and save application configuration from a JSON file
- **API Credential Management**: Retrieve and store API ID and hash, with user prompting for input if necessary
- **GDPR Mode**: Implement and manage GDPR mode to minimize personal data in exports
- **Telegram API Interaction**: Utilize Telethon functions and types for interacting with Telegram, such as `TelegramClient`, `Channel`, `Chat`, and `InputPeerUser`
- **Directory Setup**: Ensure the existence of directories for sessions, logs, and progress
- **Colored Terminal Output**: Optional use of `colorama` for colored terminal output

## 🛠️ Tech Stack
- **Backend**: Python 3.x
- **Telegram API Library**: Telethon
- **Asynchronous Operations**: asyncio
- **JSON Handling**: json
- **Logging**: logging
- **System Operations**: os, sys
- **Data Manipulation**: pandas (as `pd`)
- **Path Manipulations**: pathlib
- **Colored Terminal Output**: colorama (optional)

## 📦 Installation
### Prerequisites
- Python 3.x installed on your system
- pip package manager available
- Telegram API ID and hash obtained from the Telegram API website

### Installation Steps
1. Clone the repository using `git clone`
2. Navigate to the project directory using `cd`
3. Install the required packages using `pip install -r requirements.txt`
4. Create a `config.json` file based on the `config.example.json` template, filling in your API ID, API hash, and GDPR mode preference

## 💻 Usage
1. Run the application using `python app.py`
2. Follow the prompts to input your API ID and hash if not already saved in the configuration
3. Utilize the application's features, such as inviting users to channels, getting channel participants, and more

## 📂 Project Structure
```markdown
.
├── app.py
├── config.example.json
├── config.json
├── requirements.txt
├── sessions
├── logs
└── progress
```

## 🤝 Contributing
Contributions are welcome and appreciated. To contribute, please fork the repository, make your changes, and submit a pull request.

## 📝 License
This project is licensed under the [MIT License](https://opensource.org/licenses/MIT).

## 📬 Contact
For any questions, issues, or concerns, please contact us at [glebanya.com@gmail.com](mailto:glebanya.com@gmail.com).
