import requests
from bs4 import BeautifulSoup

def main():
    url = "https://docs.google.com/document/d/e/2PACX-1vSvM5gDlNvt7npYHhp_XfsJvuntUhq184By5xO_pA4b_gCWeXb6dM6ZxwN8rE6S4ghUsCj2VKR21oEP/pub"
    
    try:
        # Fetch data via network
        response = requests.get(url, timeout=10)
        response.raise_for_status()
    except Exception as e:
        print(f"Failed to fetch data: {e}")
        return

    soup = BeautifulSoup(response.text, 'html.parser')
    
    grid = {}
    max_x = 0
    max_y = 0

    table = soup.find('table')
    if not table:
        print("No table found in the document.")
        return

    rows = table.find_all('tr')
    
    # Skip header row
    for row in rows[1:]:
        cols = row.find_all('td')
        if len(cols) >= 3:
            try:
                x = int(cols[0].get_text(strip=True))
                char = cols[1].get_text(strip=True)
                y = int(cols[2].get_text(strip=True))
                # To handle special characters correctly if they are empty
                if not char and len(cols[1].contents) > 0:
                     char = " "
                grid[(x, y)] = char
                max_x = max(max_x, x)
                max_y = max(max_y, y)
            except ValueError:
                continue

    for y in range(max_y + 1):
        line = []
        for x in range(max_x + 1):
            line.append(grid.get((x, y), ' '))
        print(''.join(line))

if __name__ == "__main__":
    main()
