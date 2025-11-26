import json
import requests
from bs4 import BeautifulSoup
from bs4.element import Tag
from pathlib import Path

# --- Constants ---
BASE_URL = "https://www.phasics.com"
PRODUCT_LIST_URL = f"{BASE_URL}/en/all-products/?categories__slug=wfs-wavefront-sensors"
OUTPUT_DIR = Path("data")
OUTPUT_FILE = OUTPUT_DIR / "products.json"


def make_absolute_url(href: str, base_url: str = BASE_URL) -> str:
    """Checks if a URL is relative and converts it to an absolute URL if needed."""
    if href.startswith("http"):
        return href
    # Stripping to avoid double slashes
    return f"{base_url.rstrip('/')}/{href.lstrip('/')}"


def normalize_whitespace(text: str) -> str:
    """Removes extra whitespace, newlines, and non-breaking spaces."""
    if not text:
        return ""
    text = text.replace("\xa0", " ")
    return " ".join(text.split())


def get_clean_text(element: Tag | None, default: str = "N/A") -> str:
    """
    Safely extracts and cleans text from a BeautifulSoup element (a Tag).
    Handles None elements and normalizes whitespace.
    """
    if not element:
        return default
    return normalize_whitespace(element.get_text(separator=" "))



def get_product_links() -> list[str]:
    """
    Fetches the main products page and extracts the links to individual product pages.
    
    Returns:
        A list of full URLs to the product detail pages.
    """
    print("Fetching product list from main page...")
    try:
        response = requests.get(PRODUCT_LIST_URL)
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"Error fetching the main products page: {e}")
        return []

    soup = BeautifulSoup(response.content, "lxml")
    links = []
    for a_tag in soup.find_all("a", class_="cta-zin"):
        href = a_tag.get("href")
        if href:
            links.append(make_absolute_url(href))
    
    print(f"Found {len(links)} product links.")
    return links

def scrape_product_details(url: str) -> dict | None:
    """
    Scrapes all required details from a single product page.

    Args:
        url: The URL of the product page to scrape.

    Returns:
        A dictionary containing the scraped product data, or None if an error occurs.
    """
    print(f"Scraping: {url}")
    try:
        response = requests.get(url)
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"  -> Failed to fetch product page: {e}")
        return None

    soup = BeautifulSoup(response.content, "lxml")
    product_data = {}

    try:
        # Product Code
        product_code = soup.find("h1").get_text(strip=True)
        product_data["Product Code"] = product_code

        # Description
        product_data["Description"] = get_clean_text(soup.find("p", class_="product-intro"))

        # Key Features & Applications
        def extract_list_items(title_text):
            title_tag = soup.find("h2", string=lambda t: t and title_text.lower() in t.lower())
            if title_tag and title_tag.find_next_sibling("ul"):
                return [get_clean_text(li) for li in title_tag.find_next_sibling("ul").find_all("li")]
            return []
        
        product_data["Key Features"] = extract_list_items("Key features")
        product_data["Applications"] = extract_list_items("Applications")
        
        # Image Link
        image_link = "N/A"
        figure_tag = soup.find("div", class_="product-figure")
        if figure_tag:
            image_tag = figure_tag.find("img")
            if image_tag and image_tag.get("src"):
                image_link = make_absolute_url(image_tag["src"])
        product_data["Image Link"] = image_link

        # Documents (handling JavaScript-gated downloads)
        documents = []
        downloads_header = soup.find("h2", string=lambda t: t and "downloads" in t.lower())
        if downloads_header:
            # the relevant buttons are within the parent container of this header
            downloads_section = downloads_header.find_parent("div")
            if downloads_section:
                for button_tag in downloads_section.find_all("button", class_="download-file"):
                    doc_name = button_tag.get("data-title")
                    if doc_name:
                        documents.append({
                            "name": doc_name,
                            "link": "N/A - Gated Download via JavaScript"
                        })
        product_data["Documents"] = documents

        # Specs Table
        specs = {}
        specs_table = soup.find("table", class_="specTable")
        if specs_table:
            for row in specs_table.find_all("tr"):
                key_cell = row.find("td", class_="specification-item-key")
                value_cell = row.find("td", class_="specification-item-value")
                
                if key_cell and value_cell:
                    key = get_clean_text(key_cell)
                    value = get_clean_text(value_cell)
                    if key and value:
                        specs[key] = value
        product_data["Specs"] = specs
        
        return {product_code: product_data}

    except Exception as e:
        print(f"  -> Error parsing details for {product_code if 'product_code' in locals() else url}: {e}")
        return None

def main():
    """Main function to orchestrate the scraping process."""
    product_links = get_product_links()
    if not product_links:
        print("No product links found. Exiting.")
        return

    all_products_data = {}
    failed_urls = []
    for link in product_links:
        product_details = scrape_product_details(link)
        if product_details:
            all_products_data.update(product_details)
        else:
            failed_urls.append(link)
    
    if not all_products_data:
        print("----------------------------------")
        print("COULD NOT SCRAPE ANY PRODUCT DATA!")
        print("----------------------------------")
        return

    # Ensure the output directory exists
    OUTPUT_DIR.mkdir(exist_ok=True)

    print(f"Saving {len(all_products_data)} successfully scraped products to {OUTPUT_FILE}...")
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(all_products_data, f, indent=4, ensure_ascii=False)

    print("\n--- Scraping Summary ---")
    print(f"Successfully scraped: {len(all_products_data)} products")
    if failed_urls:
        print(f"FAILED TO SCRAPE: {len(failed_urls)} products")
        print("Failed URLs:")
        for url in failed_urls:
            print(f"  - {url}")
    print("------------------------")
    
    print("\nScraping complete!")


if __name__ == "__main__":
    main()
