#!/usr/bin/env python3
import os
import re
import asyncio
import aiohttp
from aiohttp_retry import RetryClient, ExponentialRetry
from aiohttp.client_exceptions import ClientConnectorError

# --- Configuration ---
FILE_EXTENSIONS = ('.md', '.MDX', '.html', '.json', '.yaml', '.py', '.js', '.ts')
EXCLUDE_DIRS = ('node_modules', '.git')
REPORT_FILENAME = 'brokenlinks.md'

# A more robust regex to find URLs and relative paths, and avoid trailing punctuation
URL_REGEX = re.compile(
    r'(\bhttps?://[a-zA-Z0-9\.\/\-_#?=&%]+)|'  # Absolute URLs
    r'([\'"]/?[\.\w\-_/]+\.(?:md|html|png|jpg|jpeg|gif|svg|pdf)[\'"])' # Relative paths with common extensions
)


async def check_external_link(session, url, file_path, line_num):
    """Checks a single external URL asynchronously."""
    if 'localhost' in url:
        return None  # Ignore localhost links
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/58.0.3029.110 Safari/537.3'
    }
    retry_options = ExponentialRetry(attempts=3, start_timeout=2, statuses={500, 502, 503, 504, 429})
    retry_client = RetryClient(client_session=session, retry_options=retry_options)

    try:
        async with retry_client.get(url, headers=headers, timeout=10, allow_redirects=True) as response:
            if response.status >= 400:
                return (file_path, line_num, url, response.status)
    except ClientConnectorError:
        return (file_path, line_num, url, "Connection Error")
    except asyncio.TimeoutError:
        return (file_path, line_num, url, "Timeout")
    except aiohttp.ClientError:
        return (file_path, line_num, url, "Client Error")
    return None

def check_internal_link(file_path, link, line_num):
    """Checks a single internal link."""
    link = link.strip('\'"') # remove quotes
    base_dir = os.path.dirname(file_path)
    target_path = os.path.normpath(os.path.join(base_dir, link))
    if not os.path.exists(target_path):
        return (file_path, line_num, link, "Not Found")
    return None

async def main():
    """Main function to scan files and check links."""
    links_to_check = []

    for root, dirs, files in os.walk('.'):
        # Exclude specified directories
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]

        for file in files:
            if file.endswith(FILE_EXTENSIONS):
                file_path = os.path.join(root, file)
                if file_path == f"./{REPORT_FILENAME}":
                    continue # Don't check the report itself

                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    for line_num, line in enumerate(f, 1):
                        for match in URL_REGEX.finditer(line):
                            url, internal_link = match.groups()
                            link = url or internal_link
                            links_to_check.append((file_path, line_num, link))

    broken_links = []
    async with aiohttp.ClientSession() as session:
        tasks = []
        for file_path, line_num, link in links_to_check:
            if link.startswith('http'):
                tasks.append(check_external_link(session, link, file_path, line_num))
            else:
                result = check_internal_link(file_path, link, line_num)
                if result:
                    broken_links.append(result)

        results = await asyncio.gather(*tasks)
        broken_links.extend([res for res in results if res])

    # Generate the report
    with open(REPORT_FILENAME, 'w') as f:
        f.write("# Broken Links Report\n\n")
        f.write("This report lists all the broken links found in the repository. Each link is listed with the file and line number it was found in.\n\n")
        f.write("---\n\n")

        if broken_links:
            # Sort by file path, then line number
            broken_links.sort()
            for file_path, line_num, link, status in broken_links:
                f.write(f"- **File:** {file_path}\n")
                f.write(f"  - **Line:** {line_num}\n")
                f.write(f"  - **Broken Link:** {link}\n")
                f.write(f"  - **Status:** {status}\n\n")
        else:
            f.write("No broken links found.\n")

    print(f"Done. The report has been saved to {REPORT_FILENAME}")

if __name__ == "__main__":
    asyncio.run(main())
